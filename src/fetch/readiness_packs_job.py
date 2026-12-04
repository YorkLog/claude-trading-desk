"""作战台就绪包 09:15 + 尾盘就绪包 13:55(v6 组T · L4/T2-⑮ · 2026-08-27 · 0-LLM)

⚠️ v6 拍板钦定(2026-08-27 · 拍板 #17 作战台三类问题三答法)· 契约见 INTERFACES §5 [T]

## 两件

1. **作战台就绪包 09:15** → `var/ops_desk/readiness-<YYYYMMDD>.md`
   (读方 = 盘中作战台两场 `endgame_plan_am` / `endgame_plan` 开场冷启动 · Claude Code 本地会话直读本机路径 ·
   Cowork Project 载体已随 DEC-266 退役,「userSelectedFolders 必须勾选」那条边随之消失)。
   内容:在途腿全量(持仓卖出腿与研究观察腿 · 夜里不武装买入腿 · DEC-338)/ 持仓与保护位(无保护腿标红)/ 雷达晨态(A 组表,标
   「数据时点=昨日 EOD」)/ 相位 / 昨夜结论摘要 / 在途腿参数块 / **🧮 组合侧四数**(与证据包同算式 · 2026-09-10)。
   🔴 头部铁规(AUDIT §3 原文):**本包为 09:15 快照,仅冷启动上下文;任何状态类
   问题(在途腿是否 fired / 现价)必须现查 PG+MCP** ——否则 09:26 扳机 fired 后按
   09:15 快照错答。

2. **尾盘就绪包 13:55** → `var/outputs/endgame_readiness-<YYYYMMDD>.md`
   (下午场 13:05 §3 例行 / 14:30 §4 尾盘窗读)。
   内容:当日 fired 未处置(置顶)/ 在途腿余量(尾盘窗可能触发)/ 正T 当日
   已买未平(执行官做T 腿 · 14:48 close_trigger 同源)/ t1_qualifier 快照 / event_inbox
   未消化 / 持仓现价 vs 保护位距离(`holdings.current_price` · 盘中 iFinD 实时同步)/ **🚩 红旗门**(`#504` · 两槽撤腿依据
   `hard_red_flag:<flag_id>` 的取数面 · 与 10:25 那份同一个函数)/ **🧮 组合侧四数**
   (2026-09-10 pm 槽实证补:此前两份包不印,槽自己把「实仓 + 在途」比现金线写成「装不下」)/ 相位 rt1330。

**留给 LLM 的是什么**:作战台的三类问题作答(执行翻译/异动归因/临场快核)、
执行官盘中裁量(程序底线之内全权 · 买入当场写五行 · DEC-338)——两件就绪包只是冷启动数据面,判断全在 LLM 侧。
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from src.core.exec_card import (
    render_cycle_phase_line,
)  # DEC-218 D0 · 持仓行「主力周期段」单一渲染口
from src.core.logging import get_logger
from src.core.stage_words import relations_text
from src.core.time_utils import now_cn, today_cn
from src.db.holdings import exposure_pct_display as _expo_display  # DEC-215 §1.3 · 缺位显 `?`
from src.db.pool import transactional
from src.db.redflag_gate import read_redflags_bulk  # `#504` · 两槽撤腿依据 hard_red_flag:<flag_id>
from src.fetch.desk_selfcheck import render_desk_selfcheck
from src.fetch.intraday_readings import limit_pool_codes, render_readings_lines  # DEC-218 ⑧-5
from src.fetch.plan_card_blocks import render_broker_blocks
from src.fetch.sector_accumulation import render_accumulation_lines  # DEC-287 M-3 · 板块吸筹一段
from src.fetch.sector_state import render_radar_lines  # DEC-218 D10 · 雷达渲染单一出口
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_ROOT = Path(__file__).resolve().parents[2]
_OPS_DESK_DIR = _ROOT / "var" / "ops_desk"
_OUTPUTS_DIR = _ROOT / "var" / "outputs"
_PACK_DIR = _ROOT / "var" / "evidence_pack"
#: 两槽要按页翻的昨夜证据包两页(DEC-270 3.1-C ③ · T-1 底图 · 只读不重裁)· (人话名, 页标题前缀)
_PACK_PAGES: tuple[tuple[str, str], ...] = (
    ("F0 入围名单", "## F0 入围名单"),
    ("研究选票回踩窗", "## 研究选票回踩窗"),
)


def _names(conn: psycopg.Connection[Any], codes: list[str]) -> dict[str, str]:
    if not codes:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT code, name FROM stocks WHERE code = ANY(%s)", (codes,))
        return {str(r["code"]): str(r["name"] or "") for r in cur.fetchall()}


def _armed_legs(conn: psycopg.Connection[Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT trigger_id, code, leg, trigger_type, value, tier, expiry, arm_side,
                   suggested_position_pct, stop_price, playbook_id, armed_by, pipeline, confirm,
                   -- W1-2(2026-09-11):卡面腿行按 stop_basis 分支印核对口径(#573 误登治本)
                   mechanical_checks, action_on_fire
            FROM trigger_ledger WHERE status='armed'
            ORDER BY (tier='executable') DESC, code
            """
        )
        return [dict(r) for r in cur.fetchall()]


def _holdings_with_guard(conn: psycopg.Connection[Any]) -> list[dict[str, Any]]:
    """持仓 + 该仓卖出侧保护腿(无 armed 保护腿 = 标红行)· 占比走派生(DEC-215 §1.3)."""
    from src.db.holdings import exposure_map

    expo = exposure_map()
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            -- 🔴 DEC-215 §1.3 / PLAN 6.6:不再读 raw 意图列当占比,
            --    真占比由 `holdings.exposure_map()` 在 python 侧补(派生只在 `active_exposure` 一处)。
            SELECT h.code, h.quantity_shares, h.current_price,
                   h.last_buy_date,
                   (SELECT json_agg(json_build_object(
                        'trigger_id', tl.trigger_id, 'value', tl.value,
                        'leg', tl.leg, 'armed_by', tl.armed_by, 'tier', tl.tier,
                        -- 2026-10-09 检查优化官:「保护位」只认向下卖腿(上方兑现 / 纪律腿不是保护)
                        'trigger_type', tl.trigger_type,
                        -- 2026-10-09 ⑥(b):兑现腿目标(exit_structure.realize_target)随腿带出 · 保护行并排两个数
                        'mechanical_checks', tl.mechanical_checks))
                    FROM trigger_ledger tl
                    WHERE tl.code = h.code AND tl.status='armed'
                      AND tl.arm_side='sell') AS guards
            FROM holdings h WHERE h.closed_at IS NULL ORDER BY h.code
            """
        )
        out: list[dict[str, Any]] = []
        for r in cur.fetchall():
            row = dict(r)
            e = expo.get(str(row["code"])) or {}
            row["exposure_pct"] = e.get("exposure_pct")
            row["exposure_basis"] = e.get("basis")
            out.append(row)
        return out


def _downside_guards(guards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """卖出侧活腿里的**向下**保护腿(`trigger_type='below'`)· 纯函数.

    🔴 2026-10-09(检查优化官 · pm 就绪包实证):原「保护位」取全部卖出侧活腿的最小值 ⇒ XXXXXX 只有一条上方 N 的
    纪律位观察腿,被印成「保护位 17.7 · 距保护位 −48%」,而它其实**没有任何向下保护腿**(两槽 LLM 读这一行)。
    上方腿(兑现 / 中继 / 纪律位)照常列出,但不冒充保护位;旧行缺 `trigger_type` 键 ⇒ 按向下处理(不漏报保护)。
    """
    return [g for g in guards if str(g.get("trigger_type") or "below") == "below"]


_NO_DOWNSIDE_FLAG = "🔴无向下保护腿"


def _guard_txt(g: dict[str, Any], *, with_armer: bool) -> str:
    """持仓保护行里的一条卖腿「#id 腿名@价」· 兑现腿并排印目标与触发两个数(2026-10-09 ⑥(b))."""
    from src.core.exec_card import realize_price_pair

    rp = realize_price_pair(g.get("mechanical_checks"), g.get("value"))
    armer = f"({g.get('armed_by')})" if with_armer else ""
    return f"#{g['trigger_id']} {g.get('leg') or ''}@{g['value']}{armer}" + (
        f"〔🎯 {rp}〕" if rp else ""
    )


def _leg_how(r: dict[str, Any]) -> str:
    """armed 腿行的「触发方式」· event 腿印事件条件 · 兑现腿并排目标与触发两个数(2026-10-09 ⑥(b))."""
    # 🔴 #448 ②:event 型腿的 value 恒 0,套价格模板会印成「价 ≥ 0.00」= 看着像恒真坏腿;印事件条件
    if str(r.get("trigger_type")) == "event":
        _cond = str(r.get("confirm") or "").strip().replace("\n", " ")[:60]
        return f"事件型 · {_cond or '(confirm 空)'}"
    from src.core.exec_card import realize_price_pair

    rp = realize_price_pair(r.get("mechanical_checks"), r.get("value"))
    return f"{r['trigger_type']} {r['value']}" + (f"〔🎯 {rp}〕" if rp else "")


def _capacity_section(conn: psycopg.Connection[Any], d: date) -> list[str]:
    """「🧮 组合侧四数」段 · 渲染只在 `evidence_pack_render.render_capacity_lines` 一处(三包共用).

    🔴 2026-09-10 pm 槽实证:三份就绪包此前**都不印**这四个数(只有夜间证据包印),槽里的 LLM
    自己拿 `list_active_holdings` + `list_trade_plans` 相加,把「实仓 42.29% + 在途 62.30% = 104.59%
    > 现金线」写成「组合侧今天装不下任何新仓」,还把「该腾仓位」交给段 A —— 而 DEC-215 D-1 钦定
    在途不是减数,真值 = 今日可装下 57.71%。⇒ 四个数由机器印,两槽 spec 改「只抄不算」。
    段失败也要印算式(不能留空 —— 空 = 槽又得自己算)。
    """
    try:
        from src.fetch.evidence_pack_render import render_capacity_lines

        with conn.transaction():  # savepoint:本段失败不毒化外层事务
            return render_capacity_lines(conn, trade_date=d)
    except Exception as e:  # noqa: BLE001 · 单段失败不毁整包
        return [
            f"## 🧮 组合侧四数 —— ⚠️ 本段没查成({type(e).__name__})",
            "- 别自己相加:① 今日可装下 = 现金线 − 实仓市值占比(`get_holdings_summary().total_position`),"
            "**在途不是减数**;②③④ 在途 / 最坏敞口 / 现金可买上限走 "
            "`list_trade_plans(status='armed', side='buy')` 只报不拦;算不出写 `unknown`。",
        ]


# 🔴 `_radar_morning` 于 2026-09-04(DEC-218 D10 步 9b)搬到 `sector_state.render_radar_lines`:
#    证据包方向页与本包共用同一份渲染函数(「复用不另写一份」)。


_SQL_HOLDING_PHASES = """
SELECT DISTINCT ON (d.stock_code) d.stock_code AS code, d.cycle_phase, d.decision_date, d.update_log
FROM decisions d
JOIN holdings h ON h.code = d.stock_code AND h.closed_at IS NULL
WHERE d.voided_at IS NULL AND d.cycle_phase IS NOT NULL AND d.domain = 'stocks'
ORDER BY d.stock_code, d.decision_date DESC, d.created_at DESC
"""


def _holding_cycle_phases(conn: psycopg.Connection[Any]) -> dict[str, dict[str, Any]]:
    """每个 active 持仓最近一笔带 `cycle_phase` 的决策 → `{code: {cycle_phase, basis, decided_on}}`.

    读失败 ⇒ {}(持仓行印「未判」· warning 留痕 · 不阻断就绪包)。
    """
    out: dict[str, dict[str, Any]] = {}
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_HOLDING_PHASES)
            rows = cur.fetchall()
    except Exception as e:  # noqa: BLE001
        conn.rollback()
        logger.warning(f"ops_desk_readiness · 持仓周期段读取失败 · {type(e).__name__}: {e!s:.100}")
        return out
    for r in rows:
        basis: list[str] = []
        for entry in r.get("update_log") or []:
            if isinstance(entry, dict) and entry.get("audit") == "dec218_cycle_phase_basis":
                basis = list(entry.get("basis") or [])
        out[str(r["code"])] = {
            "cycle_phase": r.get("cycle_phase"),
            "basis": basis,
            "decided_on": r.get("decision_date"),
        }
    return out


def _anomaly_lines(cur: Any, d: date) -> list[str]:
    """最新 `fetch_anomaly_5min` 槽的强 / 中异动全量(D13:卡面只推新命中,就绪包给全量)."""
    try:
        cur.execute(
            "SELECT analysis_layer, created_at FROM intraday_analysis "
            "WHERE date=%s AND task_id='fetch_anomaly_5min' ORDER BY created_at DESC LIMIT 1",
            (d,),
        )
        row = cur.fetchone()
    except Exception as e:  # noqa: BLE001
        return [f"⚪ 异动槽读取失败({type(e).__name__})"]
    if not row:
        return ["(当日无异动槽)"]
    al = row.get("analysis_layer") or {}
    strong = al.get("anomaly_stocks_strong") or []
    mild = al.get("anomaly_stocks_mild") or []
    ts = row.get("created_at")
    out = [
        f"最新槽 @{ts.strftime('%H:%M') if ts else '?'} · 强 {len(strong)} · 中 {len(mild)}"
        f"(强 |涨跌| > {al.get('thresholds', {}).get('strong_pct', '?')}% · 中 > {al.get('thresholds', {}).get('mild_pct', '?')}%)"
    ]
    for tag, items in (("🔴", strong), ("🟡", mild)):
        for s in items[:15]:
            if not isinstance(s, dict):
                continue
            pct = s.get("pct_change")
            pct_txt = f"{float(pct):+.2f}%" if pct is not None else "?"
            out.append(f"- {tag} {s.get('code', '?')} {pct_txt} @{s.get('time') or '?'}")
    return out


def _phase_line(conn: psycopg.Connection[Any]) -> str:
    """就绪包头行的相位一行（纯文案）。

    🔴 **DEC-212 §1.5 / DEC-210 E-5 明令保留**(2026-09-02):相位到了这里之后**只被印出来给人看**,不参与任何计算 —— 这正是 E-5 保留的「显示与记录」那一类。
    ⚠️ 别把它接进就绪包里的任何判据(那就成了「相位当门」)。
    """
    try:
        from src.db.sentiment_phase import query_latest_sentiment_phase

        row = query_latest_sentiment_phase()
        if not row:
            return "相位:无数据"
        return f"相位:{row.get('phase') or row.get('rt_coarse')}(slot={row.get('slot')} @{row.get('date')})"
    except Exception as e:  # noqa: BLE001
        return f"相位:读取失败({type(e).__name__})"


def _regime_header_line() -> str:
    """首屏「资金主导方」一行(DEC-261 D1 · 批 3 后半 · 只印不判 · 文案单一出处 `game_state_lines`).

    与 `_phase_line` 同款:到了这里**只被印出来给人看**,不参与任何判据(不改仓位)。
    """
    try:
        from src.db.game_state import latest_market_state
        from src.fetch.game_state_lines import market_regime_header_line

        return market_regime_header_line(latest_market_state())
    except Exception as e:  # noqa: BLE001
        return f"🏷 资金主导方:读取失败({type(e).__name__})"


def _panorama_line() -> str:
    """首屏「市场全景」一行(DEC-270 ⑤ · T-1 底图 · 只印)."""
    try:
        from src.fetch.market_panorama import latest_panorama
        from src.fetch.market_panorama_lines import panorama_one_line

        return panorama_one_line(latest_panorama())
    except Exception as e:  # noqa: BLE001
        return f"🧭 市场全景:读取失败({type(e).__name__})"


def _battle_plan_block(conn: psycopg.Connection[Any], d: date) -> list[str]:
    """环境档 + 作战计划(夜里的底图 · DEC-338)+ 持仓明日剧本(三份就绪包共用一处印面 · 读失败如实印)."""
    from src.fetch.battle_plan_lines import readiness_block

    out = readiness_block(conn, d)
    # 🔴 #1147(整链 · DEC-331):开场印「近 3 个交易日新生效的执行规则」(与证据包同一个函数 · 读失败如实印)
    try:
        from src.fetch.chain_night_pages import recent_rules_lines

        out += ["", *recent_rules_lines(d, conn=conn)]
    except Exception as e:  # noqa: BLE001
        out += ["", f"- 近 3 个交易日新生效的执行规则:没读成({type(e).__name__})"]
    # 🔴 DEC-287 F-1 / D-3(2026-10-14):#901 战术事件摘要(四样读数键 tape_absorb / big_order_dir /
    #    sector_strength / order_book)+ 竞价快照 + #902~#910 读数指针 —— 全部已在算,只接不算
    try:
        from src.db.battle_plan import read_plan
        from src.fetch.tactic_digest import readings_block

        plan = read_plan(conn, d) or {}
        # 夜里不再出买单(DEC-338)⇒ 逐只名次只对持仓剧本里的票印(盯盘面的票在 #901 段)
        codes = sorted({str(x.get("code")) for x in plan.get("holdings_scripts") or []})
        out += ["", *readings_block(conn, d, codes)]
    except Exception as e:  # noqa: BLE001 · 读数段失败不毁就绪包
        logger.warning(f"readiness · 读数段失败 · {type(e).__name__}: {e!s:.120}")
        out += ["", f"## #901 / 读数指针 · 本段没读成({type(e).__name__})"]
    return out


def _flow_temp_lines(conn: psycopg.Connection[Any], d: date) -> list[str]:
    """「方向资金温度」段(DEC-270 3.1-C ① · 读数表 5 分钟 job 落的当日行 · 读失败如实一行)."""
    try:
        from src.fetch.direction_flow_temp import latest_row, temperature_lines

        with conn.transaction():  # savepoint:读失败不毒化外层事务
            row = latest_row(conn, d)
        return temperature_lines(row)
    except Exception as e:  # noqa: BLE001
        return ["## 方向资金温度", f"⚪ 读取失败({type(e).__name__})—— 不是「方向没资金」"]


def _game_price_lines(d: date, codes: list[str], names: dict[str, str], what: str) -> list[str]:
    """「博弈价位」段(DEC-270 3.1-C ② · T-1 价位锚 · 文案单一出处 `game_state_lines.game_price_line`).

    回看 15 个自然日:长假后首日(10-08 读 09-30)默认 5 天会全部读空,把「假期」渲染成「没有博弈行」。
    """
    head = f"## 博弈价位(T-1 底图 · {what} · 只摆价位锚,现价对读数表比 · DEC-270 3.1-C ②)"
    if not codes:
        return [head, "(无)"]
    try:
        from src.db.game_state import stock_state_map_leq
        from src.fetch.game_state_lines import game_price_line

        m = stock_state_map_leq(d, codes, max_back_days=15)
    except Exception as e:  # noqa: BLE001
        return [head, f"⚪ 博弈表读取失败({type(e).__name__})—— 不是「没有价位」"]
    ident = _identity_cells(d, codes, m)
    return [
        head,
        *(
            f"- {c} {names.get(c, '')} · {game_price_line(m.get(c))}"
            + (f" · {ident[c]}" if ident.get(c) else "")
            for c in codes
        ),
    ]


def identity_cell(
    quant: float | None, pctile: float | None, label: str | None, badge: str | None
) -> str:
    """「盘中量化活跃度 40(全宇宙 p85)· 画像 宽基ETF+散户(同类历史 T+5 …)」(纯函数 · 2026-10-20 · #983).

    两个「量化」不是同一件事:这里印的是**盘中**量化交易活跃度(分钟形态);画像里的量化分是持仓 / 控盘口径,不在本格。
    """
    bits: list[str] = []
    if quant is not None:
        bits.append(
            f"盘中量化活跃度 {quant:.0f}"
            + (f"(全宇宙 p{round(pctile * 100):d})" if pctile is not None else "")
        )
    if label:
        bits.append(f"画像 {label}" + (f"({badge})" if badge else ""))
    return " · ".join(bits)


def _yi(v: float) -> str:
    return f"{v / 1e8:+.2f} 亿"


def money_t1_cell(margin: list[dict[str, Any]], active: dict[str, Any] | None) -> str:
    """「融资余额 161.3 亿(Δ1d −3.2 亿 @10-19)· 昨主动买卖差(内外盘 @10-19)全天 +1.69 亿〔tushare 内外盘〕· 尾盘 30 分 −0.20 亿〔iFinD 3 秒档〕」(纯函数 · #983 ⑥ / §2-④).

    `margin` = 两融明细最近几日(新 → 旧 · 早上 09:15 已有 T-1 · 比博弈表融资列新一天);
    `active` = `large_order_flow.t1_active_diff` 的两半(2026-11-06 换源 ·用户(略)「就这样」):
    **全天** ← tushare 内外盘 `tdx_stock_daily`(外盘 − 内盘 × 100 × 均价 · 19:40 全市场);
    **尾盘 30 分** ← `large_order_flow_5m` 14:30 起的槽(就绪包要印的票 · iFinD 3 秒快照 · 断时腾讯兜底)。
    两半各写来源;某一半缺 ⇒ 写「缺 · 原因」不静默、不拿更早的一天顶;`active` 为 None(读口没跑)⇒ 整半句不印。
    """
    bits: list[str] = []
    if margin and margin[0].get("rzye") is not None:
        cur = float(margin[0]["rzye"])
        txt = f"融资余额 {cur / 1e8:.1f} 亿"
        deltas = []
        for k, lag in (("Δ1d", 1), ("Δ5d", 5)):
            if len(margin) > lag and margin[lag].get("rzye") is not None:
                deltas.append(f"{k} {(cur - float(margin[lag]['rzye'])) / 1e8:+.1f} 亿")
        d0 = margin[0].get("trade_date")
        txt += f"({' · '.join(deltas)}{' ' if deltas else ''}@{str(d0)[5:]})" if d0 else ""
        bits.append(txt)
    # rule:reading.active_diff_not_big_order · 全盘内外盘差,不是大单;主力方向读三家现成值
    if active:
        day = active.get("day")
        tag = f" @{str(day)[5:10]}" if day else ""
        full = active.get("full")
        full_txt = (
            f"全天 {_yi(float(full))}〔{active.get('full_src') or 'tushare 内外盘'}〕"
            if full is not None
            else f"全天 缺({active.get('full_missing') or '无数'})"
        )
        tail = active.get("tail")
        tail_txt = (
            f"尾盘 30 分 {_yi(float(tail))}"
            + (f"〔{active['tail_src']}〕" if active.get("tail_src") else "")
            if tail is not None
            else f"尾盘 30 分 缺({active.get('tail_missing') or '无数'})"
        )
        bits.append(f"昨主动买卖差(内外盘{tag}){full_txt} · {tail_txt}")
    return " · ".join(bits)


def chip_stale_note(chip_day: Any, game_day: Any) -> str:
    """筹码分布不是博弈行那一天 ⇒「⚠ 筹码图 @10-15(旧)」(纯函数 · #983 §2-⑥)· 回踩支撑 / 上下方筹码是按旧图算的."""
    if chip_day is None or game_day is None or str(chip_day) >= str(game_day):
        return ""
    return f"⚠ 筹码图 @{str(chip_day)[5:]}(旧 · 回踩支撑 / 上下方筹码按旧图)"


def cycle_cell(eq: dict[str, Any] | None) -> str:
    """持仓本周期 MFE / MAE / 回吐(纯函数 · #983 ⑧)· 不是持仓 / 无行 ⇒ 空串."""
    if not eq:
        return ""

    def _p(v: Any, fmt: str) -> str:
        try:
            return format(float(v), fmt)
        except (TypeError, ValueError):
            return "—"

    return (
        f"本周期 最大浮盈 {_p(eq.get('mfe_high'), '+.1f')}% · 最大浮亏 {_p(eq.get('mae'), '+.1f')}% · "
        f"回吐 {_p(eq.get('giveback_pct'), '.0f')}%"
    )


def _margin_rows(conn: Any, code: str, d: date) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT trade_date, rzye FROM margin_detail_daily WHERE code = %s AND trade_date < %s "
            "ORDER BY trade_date DESC LIMIT 6",
            (code, d),
        ).fetchall()
    ]


def _large_order_rows(conn: Any, code: str, d: date) -> dict[str, Any]:
    """`money_t1_cell` 的「昨主动买卖差」两半(名字沿用 · 2026-11-06 起返两半的 dict · 读口单一真相 `large_order_flow.t1_active_diff`)."""
    from src.fetch.large_order_flow import t1_active_diff

    return t1_active_diff(conn, code, d)


def _identity_cells(d: date, codes: list[str], m: dict[str, Any]) -> dict[str, str]:
    """博弈价位行尾的身份格(盘中量化活跃度 + 画像与同类校准)· 读失败只少这一格(不印成「没有」)."""
    try:
        from src.db.desk_quick_review import pctile_of
        from src.db.pool import db_session
        from src.fetch.forward_calibration_job import render_calibration_badge

        out: dict[str, str] = {}
        with db_session() as conn:
            uni_cache: dict[Any, list[float]] = {}
            for c in codes:
                row = m.get(c) or {}
                q = row.get("quant_participation")
                td = row.get("trade_date")
                pct = None
                if q is not None and td is not None:
                    if td not in uni_cache:
                        uni_cache[td] = [
                            float(r["q"])
                            for r in conn.execute(
                                "SELECT quant_participation AS q FROM stock_game_state_daily "
                                "WHERE trade_date = %s AND quant_participation IS NOT NULL",
                                (td,),
                            ).fetchall()
                        ]
                    pct = pctile_of(float(q), uni_cache[td])
                pr = conn.execute(
                    "SELECT label FROM chip_persona_daily WHERE code = %s AND trade_date <= %s "
                    "ORDER BY trade_date DESC LIMIT 1",
                    (c, d),
                ).fetchone()
                label = pr["label"] if pr else None
                badge = (
                    render_calibration_badge(conn, d, "persona_label", str(label))
                    if label
                    else None
                )
                cell = identity_cell(None if q is None else float(q), pct, label, badge or None)
                money = money_t1_cell(_margin_rows(conn, c, d), _large_order_rows(conn, c, d))
                # 筹码图日期 = 博弈行上下方筹码 / 回踩支撑所用的那张(tushare · 2026-11-06 起全系统只此一套筹码)
                chip_row = conn.execute(
                    "SELECT max(trade_date) AS d FROM chip_cost_tushare_daily WHERE code = %s AND trade_date <= %s",
                    (c, d),
                ).fetchone()
                stale = chip_stale_note(chip_row["d"] if chip_row else None, td)
                eq = conn.execute(
                    "SELECT mfe_high, mae, giveback_pct FROM exit_quality_daily WHERE code = %s "
                    "AND cycle_state = 'open' AND as_of < %s ORDER BY as_of DESC LIMIT 1",
                    (c, d),
                ).fetchone()
                cycle = cycle_cell(dict(eq) if eq else None)
                out[c] = " · ".join(x for x in (cell, money, cycle, stale) if x)
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning(f"readiness · 身份格读失败 {type(e).__name__}: {e!s:.100}")
        return {}


def pack_page_pointers(text: str) -> dict[str, tuple[int, int]]:
    """证据包里 `_PACK_PAGES` 各页的行号区间(1 起 · 含首含尾 · 纯函数)· 页尾 = 下一个 `## ` 标题前一行."""
    lines = text.splitlines()
    out: dict[str, tuple[int, int]] = {}
    for name, prefix in _PACK_PAGES:
        start = next((i for i, ln in enumerate(lines) if ln.startswith(prefix)), None)
        if start is None:
            continue
        end = next(
            (j for j in range(start + 1, len(lines)) if lines[j].startswith("## ")), len(lines)
        )
        out[name] = (start + 1, end)
    return out


def _pack_pointer_lines(now: datetime | None = None) -> list[str]:
    """昨夜证据包两页的位置(DEC-270 3.1-C ③ · 两槽按页 Read 不整份读 · 缺件如实一行)."""
    from src.core.time_utils import court_day

    cd = court_day(now)
    p = _PACK_DIR / f"evidence_pack-{cd.strftime('%Y%m%d')}.md"
    head = f"## 昨夜证据包两页(T-1 底图 · 只读不重裁 · `{p.as_posix()}`)"
    if not p.is_file():
        return [head, f"⚪ {p.name} 不存在(昨夜非开庭夜 / 未建包)—— 两页改读 `query_intraday` 现查"]
    try:
        ptr = pack_page_pointers(p.read_text(encoding="utf-8", errors="replace"))
    except OSError as e:
        return [head, f"⚪ 读取失败({type(e).__name__})"]
    out = [head]
    for name, _ in _PACK_PAGES:
        if name in ptr:
            a, b = ptr[name]
            out.append(f"- {name}:第 {a}~{b} 行 ⇒ `Read(offset={a}, limit={b - a + 1})`")
        else:
            out.append(f"- {name}:—(本包无此页)")
    return out


def _last_night_summary(conn: psycopg.Connection[Any], d: date) -> list[str]:
    """昨夜裁决庭结论摘要(decisions 现查 · 只列关键字段不复述)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT stock_code, action_type, decision_class, holding_horizon
            FROM decisions
            WHERE task_id='daily_council' AND voided_at IS NULL
              AND created_at >= %s::date - interval '6 hours'
            ORDER BY created_at
            """,
            (d,),
        )
        rows = cur.fetchall()
    out = []
    if rows:
        for r in rows:
            out.append(
                f"- {r['stock_code']} {r['action_type']}({r['decision_class']}"
                f"{('/' + r['holding_horizon']) if r['holding_horizon'] else ''})"
            )
    else:
        out.append("(昨夜零 daily_council 行——庭缺席或首日)")
    # 🔴 DEC-218 D5(2026-09-04):做T 授权(`t_grant_daily`)与做T 参数包两段随固定价格子系统删除;
    #    新方法(0-LLM 卖出区/接回区卡)上线后由那张卡直接推,不进就绪包。
    return out


def _t1_qualified_codes(conn: psycopg.Connection[Any], d: date, cap: int = 60) -> set[str]:
    """当日点火资格单里 qualified 的码(`#541` · pm 槽 §4 候选面就在这里,红旗段要印到它们)."""
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT DISTINCT code FROM t1_qualifier_daily WHERE trade_date=%s AND qualified "
                "ORDER BY code LIMIT %s",
                (d, cap),
            )
            return {str(r["code"]) for r in cur.fetchall()}
    except Exception as e:  # noqa: BLE001 · 资格单读失败不毁整包(红旗段照印持仓 ∪ armed)
        logger.warning(f"[readiness] t1_qualifier 读取失败 · {type(e).__name__}: {e}")
        return set()


def _redflag_lines(
    conn: psycopg.Connection[Any], codes: list[str], d: date, names: dict[str, str]
) -> list[str]:
    """红旗段(`pending_work #504` · 2026-09-09)· 红旗读数的取数面(每只票带 `flag_id`).

    🪦 DEC-338(接缝批 2026-11-23):本段原是「两槽撤当日未成交买腿」的依据取数面,末行教执行官照抄
    `review_trade_plan(veto_rule='hard_red_flag:<flag_id>')`。夜里不再出买单、盘中否决前缀已退役(主会话裁定 C7 ·
    照抄会被拒)⇒ 本段改成纯读数:红旗 hard 命中的票,买入指令由写口闸门 18 照拦;持仓票命中是卖出判断的一条读数。
    下面「为什么这一段必须存在」讲的是 2026-09 的来历,取数面仍然要有(执行官要读得到 `flag_id`)。

    ## 为什么这一段必须存在

    `endgame_plan` / `endgame_plan_am` 两槽 §1 的**撤当日未成交买腿**只认两类依据:
    `hard_red_flag:<flag_id>` 与 `distribution:`。而 10:25 / 13:55 两份就绪包**没有红旗段**,
    MCP 工具面也没有 `redflag_daily` 的读口,`var/outputs/` 下无当日同名产物
    ⇒ 槽在结构上**拿不到 `flag_id`**,那一整类撤腿依据事实上无法引用,只剩 `distribution:`。
    ⇒ 一条写进 spec 的权限,因为**取数面不存在**而从未能行使
    (与 `#477`「一条死链被读成设计取舍」同型:两边都不报错,所以只能靠人撞见)。

    ## 判据与 `record_decision` 闸门 18 同源

    走 `read_redflags_bulk`(全部消费方的同一个判据),**不在这里另写一份 SQL** ——
    「hard ∧ flag ⇒ 不可下注」「hard ∧ no_data ⇒ 也不可下注(三态铁规)」两条由它给。
    本段只负责把它**印出来并带上 `flag_id`**,判断仍归执行官(撤买单依据之一 · DEC-283)。

    ⚠️ 三态如实印:`empty_table` / `stale` / `no_rows` 各说各的话 ——
    「红旗门今天没数据」与「这只票今天干净」在撤不撤腿上是**相反**的结论。
    """
    lines = [
        "\n## 🚩 红旗门(`redflag_daily` · hard 命中 ⇒ 这只票的买入指令写口照拦 · 持仓票命中 = 卖出读数 · "
        f"{len(codes)} 只 = 持仓 ∪ armed 腿 ∪ 当日资格单 · 表本身是全市场,名单外用 `query_redflags` 现查 · #541)"
    ]
    if not codes:
        return [*lines, "(今日无持仓且无 armed 腿 · 无票可核)"]
    try:
        readouts = read_redflags_bulk(conn, codes, today=d)
    except Exception as e:  # noqa: BLE001 · 单段失败不毁整包
        return [
            *lines,
            f"⚠️ **本段没查成**({type(e).__name__})—— 不是「今天没有红旗」,红旗读数本刻不可用",
        ]
    hard_hit = 0
    for code in sorted(codes):
        ro = readouts.get(code)
        nm = names.get(code, "")
        if ro is None or ro.status == "empty_table":
            lines.append(f"- ⚠️ {code} {nm}:红旗门**无任何数据**(不是「干净」)")
            continue
        if ro.status == "stale":
            lines.append(f"- ⚠️ {code} {nm}:红旗批**过期**(as_of {ro.as_of})· 不可当今日判据")
            continue
        if ro.status == "no_rows":
            # 三态铁规:该票当日零行 = hard 缺判,不是 pass
            lines.append(f"- ⚠️ {code} {nm}:当日批内**零行** = hard 缺判(as_of {ro.as_of})")
            continue
        hard = [r for r in ro.rows if r.get("severity") == "hard" and r.get("state") == "flag"]
        hard_nd = [
            r for r in ro.rows if r.get("severity") == "hard" and r.get("state") == "no_data"
        ]
        adv = [r for r in ro.rows if r.get("severity") == "advisory" and r.get("state") == "flag"]
        if hard or hard_nd:
            hard_hit += 1
            ids = " / ".join(
                f"`{r['flag_id']}`" + (f"({str(r.get('detail'))[:40]})" if r.get("detail") else "")
                for r in (*hard, *hard_nd)
            )
            lines.append(f"- 🔴 {code} {nm}:{ids}" + (" · 含 no_data 档" if hard_nd else ""))
        elif adv:
            lines.append(
                f"- 🟡 {code} {nm}:advisory {' / '.join(str(r['flag_id']) for r in adv)}"
                "(放行带标注 · 不拦买入)"
            )
        else:
            lines.append(f"- ✅ {code} {nm}:hard 全 pass(as_of {ro.as_of})")
    lines.append(
        f"  · 🔴 **口径**:hard ∧ flag **与** hard ∧ no_data 都是「不可下注」"
        f"(三态铁规:no_data 折叠成 pass = 自我复刻)· 当日 hard 命中 **{hard_hit}** 只 · "
        "买入指令由写口闸门 18 照拦(不用另写撤单);持仓票命中 ⇒ 把 `flag_id` 写进卖出判断的读数"
    )
    return lines


@transactional(operation="ops_desk_readiness_run")
def run_ops_desk_readiness(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    d = today_cn()
    legs = _armed_legs(conn)
    holds = _holdings_with_guard(conn)
    all_codes = sorted({str(r["code"]) for r in legs} | {str(h["code"]) for h in holds})
    names = _names(conn, all_codes)
    lines = [
        f"# 作战台就绪包 · {d.isoformat()} 09:15(0-LLM · ops_desk_readiness)",
        "",
        "> 🔴 **本包为 09:15 快照,仅冷启动上下文。任何状态类问题(在途腿是否已 fired /",
        "> 持仓现价 / 现金)必须现查 PG+MCP,禁止按本包快照作答**(09:26 竞价扳机在",
        "> 本包之后 fire——按快照答 = 必然错答)。",
        "",
        _panorama_line(),  # DEC-270 ⑤ · 市场全景一行(T-1 底图 · 详见证据包「市场全景页」)
        "",
        # 🔴 首屏 = 环境档 + 作战计划(夜里的底图 · 不是买单 · DEC-338)+ 持仓明日剧本 —— 执行官 09:20 起判竞价、09:26 盘前预期表与认线
        *_battle_plan_block(conn, d),
        "",
        # 设计稿 DESIGN-2026-10-20 M3 · 执行官自评(近 10 个交易日 指令 / 放过 / 快核拒 ⇒ 之后表现 · 照做会怎样)· 开场答一句
        *render_desk_selfcheck(conn, d),
        f"## 在途腿全量({len(legs)} 腿 · 持仓卖出腿与研究观察腿 · 没有买入预案:买入由执行官当场下)",
    ]
    for r in legs:
        nm = names.get(str(r["code"]), "")
        _how = _leg_how(r)  # event 腿印事件条件(#448 ②)· 兑现腿并排两个数(2026-10-09 ⑥(b))
        lines.append(
            f"- #{r['trigger_id']} {r['code']} {nm} {r['leg'] or ''} {_how} "
            f"tier={r['tier']} by={r['armed_by']} exp={r['expiry']}"
        )
    if not legs:
        lines.append("(无在途腿)")
    lines += ["", f"## 持仓与保护位({len(holds)})"]
    # DEC-218 D0(2026-09-04 · 步 10)· 每个持仓行印「主力周期段:X · 依据 n 条」(最近一笔带段的决策)
    phases = _holding_cycle_phases(conn)
    for h in holds:
        nm = names.get(str(h["code"]), "")
        guards = h.get("guards") or []
        _ph = phases.get(str(h["code"])) or {}
        _ph_line = render_cycle_phase_line(
            _ph.get("cycle_phase"), _ph.get("basis"), decided_on=_ph.get("decided_on")
        )
        if guards:
            gtxt = " · ".join(_guard_txt(g, with_armer=True) for g in guards) + (
                "" if _downside_guards(guards) else f" · {_NO_DOWNSIDE_FLAG}"
            )
            lines.append(
                f"- {h['code']} {nm} {float(h['quantity_shares'] or 0):.0f} 股 "
                f"({_expo_display(h['exposure_pct'], h['exposure_basis'])})· 保护:{gtxt} · {_ph_line}"
            )
        else:
            lines.append(
                f"- 🔴 {h['code']} {nm} {float(h['quantity_shares'] or 0):.0f} 股 · "
                f"**该仓当前无机器保护腿(breached_no_leg 同族 · 整行标红)** · {_ph_line}"
            )
    lines += ["", *_capacity_section(conn, d)]  # 🧮 组合侧四数(2026-09-10)
    lines += ["", *_game_price_lines(d, all_codes, names, "持仓 ∪ 在途腿的票")]  # DEC-270 3.1-C ②
    lines += ["", "## 雷达晨态(数据时点=昨日 EOD · 盘中轮动看 sector_spike 实时)"]
    lines += render_radar_lines(conn, d)
    # DEC-287 M-3(W1-F F.3)· 读方 ②:执行官看「今天钱在往哪个板块进」(数据日 = 昨日 EOD · 表未建 / 无行如实一行)
    lines += [
        "",
        "## 板块吸筹当日列(DEC-287 M-3 · 数据日 = 昨日 EOD · 「今天钱在往哪个板块进」· 方向线索不是买入资格 · 全页在证据包「板块吸筹页」)",
    ]
    lines += render_accumulation_lines(conn, d)
    lines += ["", f"## {_phase_line(conn)}", "", "## 昨夜结论摘要(decisions 现查)"]
    lines += _last_night_summary(conn, d)
    lines += ["", "## 在途腿参数块(持仓卖出腿与研究观察腿 · executable 置顶 · 数字机械渲染零转录)"]
    lines += [f"- {b}" for b in render_broker_blocks(legs, names=names)] or ["(无)"]
    lines.append(f"\n_generated_at={now_cn().isoformat()}_")
    _OPS_DESK_DIR.mkdir(parents=True, exist_ok=True)
    out = _OPS_DESK_DIR / f"readiness-{d.strftime('%Y%m%d')}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    logger.info(f"[ops_desk_readiness] {len(legs)} 腿 {len(holds)} 仓 → {out}")
    return {"status": "ok", "legs": len(legs), "holdings": len(holds), "file": str(out)}


@transactional(operation="endgame_readiness_run")
def run_endgame_readiness(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    d = today_cn()
    lines = [
        f"# 尾盘就绪包 · {d.isoformat()} 13:55(0-LLM · endgame_readiness)",
        "",
        "> 供下午场执行官冷启动(DEC-338 · 夜里给的是底图,买卖由执行官按盘面定 · 买入写五行 · 每条指令先过快核);状态类问题仍以现查为准(14:30 尾盘窗 · 14:48 扳机在后)。",
        "",
        _regime_header_line(),  # DEC-261 D1 · 首屏:资金主导方 + 七格(只印 · 不改仓位)
        _panorama_line(),  # DEC-270 ⑤ · 首屏:市场全景一行(T-1 底图)
        "",
        *_battle_plan_block(conn, d),  # DEC-283 · 环境档 + 作战计划 + 持仓剧本
        "",
    ]
    with conn.cursor(row_factory=dict_row) as cur:
        # ① fired 未处置(置顶)
        cur.execute(
            """
            SELECT trigger_id, code, leg, fired_at, fired_price, action_on_fire
            FROM trigger_ledger
            WHERE status='fired' AND disposed_at IS NULL AND fired_at::date = %s
            ORDER BY fired_at
            """,
            (d,),
        )
        fired = cur.fetchall()
        lines.append(f"## ① 当日 fired 未处置({len(fired)} · 必须逐条给终态)")
        for r in fired:
            lines.append(
                f"- 🔴 #{r['trigger_id']} {r['code']} {r['leg'] or ''} fired@"
                f"{str(r['fired_at'])[11:16]} 价 {r['fired_price']} · {str(r['action_on_fire'] or '')[:60]}"
            )
        if not fired:
            lines.append("(无)")
        # ② 正T 当日已买未平(14:48 close_trigger 卡三同源 · 执行官做T 腿 · 2026-10-18 审计 C-5 改读 desk_directives ·
        #    原读 trade_plans 固定价做T 管线 · 写方 08-25 起已死 ⇒ 每天恒印「(无)」)
        from src.fetch.close_trigger import zheng_t_open_rows

        zt = zheng_t_open_rows(conn, d)
        lines.append(f"\n## ② 正T 当日已买未平({len(zt)} · 15:00 前必平 · 14:48 扳机上卡三)")
        for r in zt:
            px = ((r.get("quick_check") or {}).get("facts") or {}).get("ref_price")
            lines.append(
                f"- 🔻 {r['code']} 正T 已买入@{px if px is not None else '价未回填'} · **必平等量** · 指令 {str(r['decision_id'])[:8]}"
            )
        if not zt:
            lines.append("(无)")
        # ③ 在途腿余量(持仓卖出腿与研究观察腿)
        legs = _armed_legs(conn)
        names = _names(conn, sorted({str(r["code"]) for r in legs}))
        lines.append(
            f"\n## ③ 在途腿余量({len(legs)} · 持仓卖出腿与研究观察腿 · 尾盘窗 14:30-15:00 可能触发)"
        )
        lines += [f"- {b}" for b in render_broker_blocks(legs, names=names)] or ["(无)"]
        # ④ t1 资格单快照
        cur.execute(
            "SELECT code, name, ignition_kind, boards, qualified FROM t1_qualifier_daily "
            "WHERE trade_date=%s ORDER BY qualified DESC, boards DESC NULLS LAST LIMIT 15",
            (d,),
        )
        t1 = cur.fetchall()
        lines.append(
            f"\n## ④ t1 资格单快照({len(t1)} · 点火资格读数 · 是读数不是名单 · 买不买按盘面写五行)"
        )
        for r in t1:
            q = "✅" if r["qualified"] else "▫️"
            lines.append(
                f"- {q} {r['code']} {r['name'] or ''} {r['ignition_kind'] or ''} 板数={r['boards']}"
            )
        if not t1:
            lines.append("(当日无 t1 资格行)")
        # ⑤ event_inbox 未消化
        cur.execute(
            "SELECT event_type, code, sector, direction, payload->>'adhoc_note' AS adhoc_note, "
            "payload->>'adhoc_at' AS adhoc_at FROM event_inbox "
            "WHERE trade_date=%s AND consumed_at IS NULL ORDER BY detected_at LIMIT 20",
            (d,),
        )
        ev = cur.fetchall()
        lines.append(f"\n## ⑤ event_inbox 未消化({len(ev)} · 两场收场前各自 consume_event_inbox)")
        for r in ev:
            lines.append(
                f"- {r['event_type']} {r['code'] or r['sector'] or ''} {r['direction'] or ''}"
                + _adhoc_note_suffix(r)
            )
        if not ev:
            lines.append("(无)")
        # D13(2026-09-05 步 11):异动卡只在**新命中**时推,全量并进就绪包 —— 最新 fetch_anomaly_5min 槽
        lines.append("\n## 当前异动(fetch_anomaly_5min 最新槽 · 卡只推新命中 · 全量在此)")
        lines += _anomaly_lines(cur, d)
        # ⑥ 持仓现价 vs 保护位(`holdings.current_price` · 盘中每 15 分钟 iFinD 同步 · 失败如实降级)
        holds = _holdings_with_guard(conn)
        lines.append(f"\n## ⑥ 持仓现价 vs 保护位({len(holds)})")
        try:
            from src.fetch.market_fuse import _fetch_quote_rows

            quotes = _fetch_quote_rows([str(h["code"]) for h in holds])
        except Exception as e:  # noqa: BLE001
            quotes = {}
            lines.append(f"⚪ 实时行情失败({type(e).__name__})——距离列缺,以下仅列保护位")
        for h in holds:
            code = str(h["code"])
            qd = quotes.get(code) or {}
            px = qd.get("price")
            guards = h.get("guards") or []
            down = _downside_guards(guards)
            gmin = min((float(g["value"]) for g in down if g.get("value")), default=None)
            dist = (
                f"距保护位 {(px - gmin) / gmin * 100:+.2f}%"
                if (px is not None and gmin is not None and gmin > 0)
                else "—"
            )
            flag = "" if down else f" {_NO_DOWNSIDE_FLAG}"
            if not down and guards:
                flag += (
                    "(上方腿 "
                    + " · ".join(_guard_txt(g, with_armer=True) for g in guards)
                    + " 不是保护位)"
                )
            lines.append(
                f"- {code} 现价 {px if px is not None else 'no_data'} · 保护位 {gmin} · {dist}{flag}"
            )
        lines += ["", *_capacity_section(conn, d)]
        # DEC-270 3.1-C ② · 博弈价位(持仓 ∪ armed ∪ 当日资格单前 30 = pm §4 候选面的取数面)
        _gp_codes = sorted(
            {str(h["code"]) for h in holds}
            | {str(x["code"]) for x in legs}
            | _t1_qualified_codes(conn, d, cap=30)
        )
        lines += [
            "",
            *_game_price_lines(
                d, _gp_codes, _names(conn, _gp_codes), "持仓 ∪ armed ∪ 当日资格单前 30"
            ),
        ]
        # ⑩ 红旗门(`pending_work #504`)· 撤腿依据 `hard_red_flag:<flag_id>` 的取数面
        #    覆盖面 = 持仓 ∪ armed 腿(槽能动的就这两类票)· 与 am 槽同一个函数,判据不分叉
        lines += _redflag_lines(
            conn,
            sorted({str(h["code"]) for h in holds} | {str(x["code"]) for x in legs}),
            d,
            _names(
                conn,
                sorted({str(h["code"]) for h in holds} | {str(x["code"]) for x in legs}),
            ),
        )
        # ⑦ 相位 rt1330
        cur.execute(
            "SELECT phase, rt_coarse, slot FROM sentiment_phase_daily "
            "WHERE date=%s ORDER BY computed_at DESC LIMIT 1",
            (d,),
        )
        ph = cur.fetchone()
        lines.append(
            f"\n相位:{(ph or {}).get('phase') or (ph or {}).get('rt_coarse') or '无当日行'}"
            f"(slot={(ph or {}).get('slot')})"
        )
        # ⑧ am 终稿指针(DEC-218 ⑧-5 · pm 槽先 Read am 终稿:不得放松 am 的任何收紧)
        # 🔴 pending_work #448(pm 槽 2026-09-07 实测):此前拼的是 `endgame_plan-2026-09-07-am-final.md`(带横杠),
        #    而终稿契约是 `-<YYYYMMDD>-am-final.md` ⇒ 永远「未产」,pm 槽若照包走会丢掉 am 的全部收紧继承
        am_final = _COWORK_OUTPUTS_DIR / f"endgame_plan-{d:%Y%m%d}-am-final.md"
        # DEC-234 C6 · pm 也读同一段涨停池快照(与 09:55 那份同一个函数)
        lines += _limit_watch_lines(conn, d)
        lines += _mainline_surge_lines(conn, d)  # #746 · 候选面第二支
        lines += _input_coverage_lines(d)  # #732
        lines.append(
            "\n## ⑧ 上午场终稿指针(当日已发指令 · 已用资金 · 已改档 · 止损只升不降 · DEC-283)"
        )
        if am_final.exists():
            try:
                first = am_final.read_text(encoding="utf-8").strip().split("\n", 1)[0][:160]
            except OSError:
                first = "(读取失败)"
            lines.append(f"- `{am_final.as_posix()}` · 首行:{first}")
        else:
            lines.append(
                "- 上午场未产终稿(缺席不兜底 · ⑧-1)· 本场按作战计划执行(`query_battle_plan` · 指令账照读)"
            )
        # ⑨ 读数表最新行(三类票分页 · ⑧-3)
        lines.append("\n## ⑨ 读数表最新行(intraday_readings_5min · 三类票 · 缺 = 未取)")
        try:
            with conn.transaction():  # savepoint:读数表缺(迁移未 apply)不毒化外层事务
                lines += render_readings_lines(
                    conn, d, names=_names(conn, _readings_codes(conn, d))
                )
        except Exception as e:  # noqa: BLE001
            lines.append(f"⚪ 读数表读取失败({type(e).__name__})")
        # DEC-270 3.1-C ①③ · 方向资金温度(spec §2 第 4 步取数面)+ 昨夜证据包两页位置
        lines += ["", *_flow_temp_lines(conn, d), "", *_pack_pointer_lines()]
    lines.append(f"\n_generated_at={now_cn().isoformat()}_")
    _OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    out = _OUTPUTS_DIR / f"endgame_readiness-{d.strftime('%Y%m%d')}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    logger.info(f"[endgame_readiness] fired={len(fired)} armed={len(legs)} → {out.name}")
    return {"status": "ok", "fired_undisposed": len(fired), "armed": len(legs), "file": str(out)}


_COWORK_OUTPUTS_DIR = _ROOT / "var" / "cowork_outputs"


def _mainline_surge_lines(conn: psycopg.Connection[Any], d: date) -> list[str]:
    """⑦b 主线页「簇内未涨停强候选」(DEC-234 A3 · `market_mainline_daily.surge_codes` · 最近一日 ≤ d).

    `#746`(2026-09-22 am 实证):endgame_plan spec §2-6 / §4 给 am 槽定的候选面第二支在包里没有取数面,
    ⑦ 快照全是已封死的票 ⇒ 两支候选面只剩一支。市场主线表 16:20 / 20:02 写,盘中读到的是**上一交易日**那份
    (今日盘中的强候选 = 今日 16:20 才算得出)—— 如实印数据日,不冒充今日。
    """
    out = [
        "\n## ⑦b 主线页「簇内未涨停强候选」(DEC-234 A3 · 第五点火源 `mainline_member_surge` · 点火资格读数 · 是读数不是名单 · 买入走 §1.1 五行 · #746)"
    ]
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT trade_date, rank, cluster_name, surge_codes, phase_reading FROM market_mainline_daily "
                "WHERE trade_date = (SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date <= %s) "
                "ORDER BY rank",
                (d,),
            )
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        out.append(f"⚪ 读取失败({type(e).__name__})· 不等于「无强候选」")
        return out
    if not rows:
        out.append("(`market_mainline_daily` 无行 · 16:20 / 20:02 那班没跑 · 不等于「无强候选」)")
        return out
    data_day = rows[0]["trade_date"]
    out.append(
        f"- 数据日 **{data_day}**(表 16:20 / 20:02 写 · 盘中读的是最近一日那份;今日强候选 16:20 后才算得出)"
        + (" · ⚠️ 非今日" if data_day != d else "")
    )
    any_surge = False
    for r in rows:
        sc = r.get("surge_codes") or []
        if isinstance(sc, str):
            import json as _json

            try:
                sc = _json.loads(sc)
            except Exception:  # noqa: BLE001
                sc = []
        if not sc:
            continue
        any_surge = True
        out.append(
            f"- **{r['cluster_name']}**(#{r['rank']} · {r.get('phase_reading') or '—'}):"
            + " · ".join(
                f"{x.get('code')}{x.get('name') or ''} {float(x.get('pct') or 0):+.1f}%"
                for x in sc[:8]
            )
        )
    if not any_surge:
        out.append("- (top 簇内无未涨停强候选 · 数据日口径)")
    return out


def _input_coverage_lines(d: date) -> list[str]:
    """就绪包「输入覆盖表」段(`#732` · 两槽 spec §0-2 明写包含,此前两份包都没有)· 复用 18:20 日报同一读口."""
    try:
        from src.fetch.ops_digest import read_pack_coverage_lines

        body = read_pack_coverage_lines(d)
    except Exception as e:  # noqa: BLE001
        body = [f"⚪ 输入覆盖表读取失败({type(e).__name__})· 不等于「输入齐全」"]
    return [
        "\n## 输入覆盖表(证据包 manifest `input_coverage` · 与 18:20 日报同一读口 · spec §6 终稿引用面 · #732)",
        *body,
    ]


def _adhoc_note_suffix(r: dict[str, Any]) -> str:
    """作战台对该事件的批注(`consume_event_inbox(consumed_by='user_adhoc')` 只批注不消化 · 2026-10-04)。"""
    note = (r.get("adhoc_note") or "").strip()
    if not note:
        return ""
    at = r.get("adhoc_at") or ""
    return f" · 🗣 作战台批注{('@' + at) if at else ''}:{note}"


def _limit_watch_lines(conn: psycopg.Connection[Any], d: date) -> list[str]:
    """⑦ 盘中涨停池快照(DEC-234 C6):`intraday_limit_watch` 当日最新一槽 · 簇 → U 码(板)· 与市场主线页同一套聚簇.

    两份盘中包共用;快照缺(池未就绪 / 非交易日 / job 未跑)⇒ 一行说明,不等于今天没涨停。
    """
    out = [
        "\n## ⑦ 盘中涨停池快照(intraday_limit_watch · 簇口径与市场主线页同源 · 盘面读数 · 是读数不是名单 · 买入走 §1.1 五行 · DEC-234 C6)"
    ]
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT data_layer, created_at FROM intraday_analysis WHERE task_id = 'intraday_limit_watch' "
                "AND date = %s ORDER BY created_at DESC LIMIT 1",
                (d,),
            )
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001
        out.append(f"⚪ 快照读取失败({type(e).__name__})")
        return out
    if not row:
        out.append(
            "(当日尚无快照 · 09:35 起每 5 分钟 · 池未就绪时 job skip 留痕 · 不等于今天没涨停)"
        )
        return out
    dl = row.get("data_layer") or {}
    if isinstance(dl, str):
        import json as _json

        try:
            dl = _json.loads(dl)
        except Exception:  # noqa: BLE001
            dl = {}
    snap = dl.get("snapshot") or {}
    codes = snap.get("codes") or {}
    cluster_of = snap.get("cluster_of") or {}
    # `#750`:`at` 是带时区的 ISO 串(`…T09:44+08:00`),`[-5:]` 取到的是时区偏移「08:00」不是时刻 ⇒ 快照永远印 @08:00
    _at = str(dl.get("at") or "")
    try:
        _hhmm = datetime.fromisoformat(_at).strftime("%H:%M") if _at else "?"
    except ValueError:
        _hhmm = _at[11:16] or "?"
    out.append(
        f"- 快照 @{_hhmm} · 簇 {len(dl.get('clusters') or [])} · 事件(本槽新增){len(dl.get('events') or [])}"
    )
    by_cluster: dict[str, list[str]] = {}
    for c, st in sorted(codes.items()):
        if st.get("st") != "U":
            continue
        by_cluster.setdefault(cluster_of.get(c, "无簇"), []).append(
            f"{c}{st.get('name') or ''} {st.get('boards')}板"
        )
    for cl in dl.get("clusters") or []:
        name = cl.get("name")
        members = by_cluster.get(name) or []
        if members:
            # DEC-306:成员 = 归这簇的票(挂名不算)· 新快照带归属家数 ⇒ 与概念家数并印
            head = (
                f"归属 {cl.get('n_home')} · 概念 U{cl.get('n_up')}/Z{cl.get('n_z')}"
                if cl.get("n_home") is not None
                else f"U{cl.get('n_up')}/Z{cl.get('n_z')}"
            )
            out.append(f"- **{name}**({head}):" + " · ".join(members[:10]))
    if by_cluster.get("无簇"):
        out.append(
            "- 无线(原因对不上盘中任何簇 · 主驱动不明 · 不算进任何簇 · DEC-306):"
            + " · ".join(by_cluster["无簇"][:10])
        )
    z = [f"{c}{st.get('name') or ''}" for c, st in sorted(codes.items()) if st.get("st") == "Z"]
    if z:
        out.append("- 炸板:" + " · ".join(z[:12]))
    return out


def _limit_watch_up_codes(
    conn: psycopg.Connection[Any], d: date
) -> dict[str, tuple[int | None, str]]:
    """`intraday_limit_watch` 当日最新一槽里封过板的码(st=U 封着 / Z 已炸)→ (板数, st) · 读失败 / 无快照返 {}."""
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT data_layer FROM intraday_analysis WHERE task_id = 'intraday_limit_watch' "
                "AND date = %s ORDER BY created_at DESC LIMIT 1",
                (d,),
            )
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"readiness · 涨停池快照读取失败(⑤ 退回细节池)· {type(e).__name__}: {e}")
        return {}
    dl = (row or {}).get("data_layer") or {}
    if isinstance(dl, str):
        import json as _json

        try:
            dl = _json.loads(dl)
        except Exception:  # noqa: BLE001
            return {}
    codes = (dl.get("snapshot") or {}).get("codes") or {}
    out: dict[str, tuple[int | None, str]] = {}
    for c, st in codes.items():
        if isinstance(st, dict) and st.get("st") in ("U", "Z"):
            try:
                b = int(st.get("boards") or 0) or None
            except (TypeError, ValueError):
                b = None
            out[str(c)] = (b, str(st["st"]))
    return out


def _readings_codes(conn: psycopg.Connection[Any], d: date) -> list[str]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT code FROM intraday_readings_5min WHERE trade_date=%s ORDER BY code",
            (d,),
        )
        return [str(r["code"]) for r in cur.fetchall()]


# rule:face.research_surface
@transactional(operation="intraday_readiness_run")
def run_intraday_readiness(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    """09:55 盘中就绪包(DEC-218 追加拍板 ⑧-5 · 供 10:00 `endgame_plan_am` 冷启动 · 镜像 13:55 那份 · DEC-234 C4b 前移).

    段落:① 在途腿全量(持仓卖出腿与研究观察腿)· ② 当日扳机回执(09:26 起 fired)· ③ 持仓与保护位 + 昨夜 cycle_phase 与依据 · 🧮 组合侧四数(只抄不算)·
    ④ 读数表最新行按三类票分页 · ⑤ 当日点火票(研究面方向内 / 概念映射方向外 · 上午封板 · 池口径)名单 · 🚩 红旗门(`#504` ·
    撤腿依据 `hard_red_flag:<flag_id>` 的取数面)· ⑥ event_inbox 未消化 · 市场标签与覆盖。
    🔴 上午场 = **执行官**(DEC-338:程序底线之内全权 · 买入当场写五行 · 每条指令先过快核),
    首屏印环境档 + 作战计划(夜里的底图)+ 持仓剧本;包只给事实不给建议;
    ⑦ 盘中涨停池快照(`intraday_limit_watch` 09:35 起 · DEC-234 C6)= am 观察名单 / pm §4 候选面的取数面。
    """
    d = today_cn()
    lines = [
        f"# 盘中就绪包 · {d.isoformat()} 09:55(0-LLM · intraday_readiness · DEC-218 ⑧-5 · DEC-234 C4b)",
        "",
        "> 供上午场执行官 10:00 例行(对照持仓剧本盘点)· DEC-338:夜里给的是底图,买卖由执行官按盘面定(买入写五行 · 卖出照持仓剧本与读数)· 每条指令先过本地快核 · 止损盘中只收紧 · 状态类问题仍以现查为准。",
        "",
        _regime_header_line(),  # DEC-261 D1 · 首屏:资金主导方 + 七格(只印 · 不改仓位)
        _panorama_line(),  # DEC-270 ⑤ · 首屏:市场全景一行(T-1 底图)
        "",
        *_battle_plan_block(conn, d),  # DEC-283 · 环境档 + 作战计划 + 持仓剧本
        "",
    ]
    with conn.cursor(row_factory=dict_row) as cur:
        # ① 在途腿全量(持仓卖出腿与研究观察腿 · 没有买入预案)
        legs = _armed_legs(conn)
        names = _names(conn, sorted({str(r["code"]) for r in legs}))
        lines.append(f"## ① 在途腿全量({len(legs)} · 持仓卖出腿与研究观察腿 · 没有买入预案)")
        lines += [f"- {b}" for b in render_broker_blocks(legs, names=names)] or ["(无)"]
        # ② 当日扳机回执(09:26 竞价扳机 + 盘中巡逻)
        cur.execute(
            """
            SELECT trigger_id, code, leg, fired_at, fired_price, action_on_fire, disposed_at
            FROM trigger_ledger WHERE fired_at::date = %s ORDER BY fired_at
            """,
            (d,),
        )
        fired = cur.fetchall()
        undisposed = [r for r in fired if r["disposed_at"] is None]
        lines.append(
            f"\n## ② 当日扳机回执(fired {len(fired)} · 未处置 {len(undisposed)} · 到价腿未 fire 先核回执,载体问题归 night_chain_status)"
        )
        for r in fired:
            flag = "🔴" if r["disposed_at"] is None else "✅"
            lines.append(
                f"- {flag} #{r['trigger_id']} {r['code']} {r['leg'] or ''} fired@{str(r['fired_at'])[11:16]} "
                f"价 {r['fired_price']} · {str(r['action_on_fire'] or '')[:60]}"
            )
        if not fired:
            lines.append("(无)")
        # ⑦ E1 高开走弱(#494 · 机械读数不是闸 · 零 spec 预算落地 —— 铁律 36.1 菜单第二条)
        #    §0.2 三件之一「留痕」就落在这里:命中逐条印进包(落盘),两个读数一起印不只印结论
        try:
            from src.analytics.e1_gap_fade import e1_hits, e1_lines

            _held = {str(h["code"]) for h in _holdings_with_guard(conn)}
            lines.append("")
            lines += e1_lines(e1_hits(conn, d), held=_held)
        except Exception as e:  # noqa: BLE001 · 单段失败不毁整包
            lines.append(
                "\n## ⑦ E1 高开走弱 —— ⚠️ 本段没查成(" + type(e).__name__ + "),不是「今天没有」"
            )
        # ③ 持仓与保护位 + 昨夜段
        holds = _holdings_with_guard(conn)
        phases = _holding_cycle_phases(conn)
        hnames = _names(conn, [str(h["code"]) for h in holds])
        lines.append(
            f"\n## ③ 持仓与保护位 + 昨夜主力周期段({len(holds)} · am 只答「段是否仍成立」,不重推)"
        )
        for h in holds:
            code = str(h["code"])
            guards = h.get("guards") or []
            gtxt = (
                " · ".join(_guard_txt(g, with_armer=False) for g in guards)
                + ("" if _downside_guards(guards) else f" · {_NO_DOWNSIDE_FLAG}")
                if guards
                else "🔴无保护腿"
            )
            ph = phases.get(code) or {}
            lines.append(
                f"- {code} {hnames.get(code, '')} {float(h['quantity_shares'] or 0):.0f} 股 · 保护:{gtxt} · "
                + render_cycle_phase_line(
                    ph.get("cycle_phase"), ph.get("basis"), decided_on=ph.get("decided_on")
                )
            )
        if not holds:
            lines.append("(无持仓)")
        lines += ["", *_capacity_section(conn, d)]
        # DEC-270 3.1-C ② · 博弈价位(持仓 ∪ 在途腿的票 · T-1 价位锚)
        _gp_codes = sorted({str(h["code"]) for h in holds} | {str(x["code"]) for x in legs})
        lines += [
            "",
            *_game_price_lines(d, _gp_codes, _names(conn, _gp_codes), "持仓 ∪ 在途腿的票"),
        ]
        # ④ 读数表最新行
        lines.append("\n## ④ 读数表最新行(intraday_readings_5min · 三类票分页 · 缺 = 未取)")
        try:
            with conn.transaction():  # savepoint:读数表缺(迁移未 apply)不毒化外层事务
                lines += render_readings_lines(
                    conn, d, names=_names(conn, _readings_codes(conn, d))
                )
        except Exception as e:  # noqa: BLE001
            lines.append(f"⚪ 读数表读取失败({type(e).__name__})")
        # ⑤ 当日点火票(上午封板 · 池口径 = ladder_2plus ∪ leaders_top10 部分覆盖)· `#636` 拆研究面 / 概念映射
        cur.execute(
            "SELECT analysis_layer FROM intraday_analysis WHERE date=%s AND task_id='fetch_limit_up_15min' "
            "ORDER BY created_at DESC LIMIT 1",
            (d,),
        )
        lay = cur.fetchone()
        pool = limit_pool_codes((lay or {}).get("analysis_layer") if lay else None)
        n_detail = len(pool)
        # 🔴 2026-10-08 · ⑤ 并进 ⑦ 同一快照的**全量封板**(`intraday_limit_watch` 最新槽 st=U):
        #    上面那份池只有 ladder_2plus ∪ leaders_top10(约 14 只 · 首板几乎全漏)⇒ 研究面首板进不来,
        #    末尾还印「方向内无当日封板」—— 10-08 09:55 包:601208 东材科技(ai_compute_chain 研究面)09:30:57
        #    首封,⑤ 漏列且断言方向内 0,am 槽自己现查才补上。快照池 09:52 = 46 只封板。
        #    首封时刻 / 封单比只有细节池有,快照补进来的码这两格印「?」(不编)。
        #    炸板(st=Z)也并进来并标「已炸」:盘中封过板就是当日点火(601208 10:17 开板 · 13:55 pm 包不该再漏它)。
        for _c, (_b, _st) in _limit_watch_up_codes(conn, d).items():
            pool.setdefault(
                _c,
                {"boards": _b, "first_seal_time": None, "seal_ratio": None, "blown": _st == "Z"},
            )
        # 🔴 `#636`(2026-09-17)· 「方向内」只有一个口径 = **研究面 key_stocks ∪ 链图**(D6 单一真相 ·
        #    与 `redflag_daily.direction_context.in_direction` / pm §4 方向闸同一判据)。概念映射命中
        #    是**方向外**,只作反向验证 —— 09-15 am 把 603186(仅概念映射)印进「方向内今日点火」,
        #    pm §4 按 key_stocks 判它方向外 ⇒ am 整节做出的候选面从一开始就产不出单。
        lines.append(
            f"\n## ⑤ 当日点火票 · 方向内(研究面 key_stocks ∪ 链图)/ 概念映射(方向外 · 只作反向验证)"
            f"(上午封板 · 池 {len(pool)} 只 = 涨停池快照全量封板 ∪ 封单细节池 {n_detail} 只 · 首封时刻只细节池有)"
        )
        try:
            from src.fetch.direction_ignition import RESEARCH_FACE_SRCS, load_direction_members

            n_hit = 0
            n_concept = 0
            with conn.transaction():  # savepoint(同上)
                members = load_direction_members(conn)
            for m in members:
                hit = sorted(set(m.members) & set(pool))
                if not hit:
                    continue
                pnames = _names(conn, hit)

                def _row(cs: list[str], _pn: dict[str, str] = pnames) -> str:
                    return " / ".join(
                        f"{c} {_pn.get(c, '')} {pool[c].get('boards') or '?'}板 首封{pool[c].get('first_seal_time') or '?'}"
                        + (" · 已炸" if pool[c].get("blown") else "")
                        for c in cs
                    )

                # DEC-313 · 方向一级不判段位 ⇒ 印它和市场线的关系 + 判断日期(过期照印「过期 · 未重判」)
                _rel = relations_text(m.line_relations, m.relations_as_of, today_cn(), max_rows=2)
                head = f"- {m.name}({m.key} · {m.tier or '未定层'} · 和市场线 {_rel})"
                research = [c for c in hit if m.members.get(c, set()) & RESEARCH_FACE_SRCS]
                concept_only = [c for c in hit if c not in research]
                if research:
                    n_hit += len(research)
                    lines.append(f"{head}【方向内 · 研究面】:{_row(research)}")
                if concept_only:
                    n_concept += len(concept_only)
                    lines.append(
                        f"{head}【概念映射 · 方向外 · 不算方向内 · 只作反向验证】:{_row(concept_only)}"
                    )
            if not n_hit:
                lines.append(
                    "(方向内(研究面)无当日封板 · 反向验证:今天点火的不在我们研究面里"
                    + (f" · 概念映射命中 {n_concept} 只见上,那是方向外" if n_concept else "")
                    + ")"
                )
        except Exception as e:  # noqa: BLE001
            lines.append(f"⚪ 方向成员读取失败({type(e).__name__})")
        # ⑦ 盘中涨停池快照(DEC-234 C6 · `intraday_limit_watch` 09:35 起每 5 分钟 · am 观察名单取数面 · DEC-244 D5 后 am 不产腿)
        lines += _limit_watch_lines(conn, d)
        lines += _mainline_surge_lines(conn, d)  # #746 · 候选面第二支(am 首缺)
        lines += _input_coverage_lines(d)  # #732
        # ⑧ 红旗门(`pending_work #504`)· 撤腿依据 `hard_red_flag:<flag_id>` 的取数面
        #    覆盖面 = 持仓 ∪ armed 腿:槽能动的就这两类票,多印一只都是噪声。
        _rf_codes = sorted(
            {str(h["code"]) for h in holds}
            | {str(x["code"]) for x in legs}
            | _t1_qualified_codes(conn, d)
        )
        lines += _redflag_lines(conn, _rf_codes, d, {**hnames, **names, **_names(conn, _rf_codes)})
        # ⑥ event_inbox 未消化
        cur.execute(
            "SELECT event_type, code, sector, direction, payload->>'adhoc_note' AS adhoc_note, "
            "payload->>'adhoc_at' AS adhoc_at FROM event_inbox "
            "WHERE trade_date=%s AND consumed_at IS NULL ORDER BY detected_at LIMIT 20",
            (d,),
        )
        ev = cur.fetchall()
        lines.append(
            f"\n## ⑥ event_inbox 未消化({len(ev)} · 上午场 consume_event_inbox(consumed_by='endgame_plan_am'))"
        )
        for r in ev:
            lines.append(
                f"- {r['event_type']} {r['code'] or r['sector'] or ''} {r['direction'] or ''}"
                + _adhoc_note_suffix(r)
            )
        if not ev:
            lines.append("(无)")
        # D13(2026-09-05 步 11):异动卡只在**新命中**时推,全量并进就绪包 —— 最新 fetch_anomaly_5min 槽
        lines.append("\n## 当前异动(fetch_anomaly_5min 最新槽 · 卡只推新命中 · 全量在此)")
        lines += _anomaly_lines(cur, d)
        # DEC-270 3.1-C ①③ · 方向资金温度(spec §2 第 4 步取数面)+ 昨夜证据包两页位置
        lines += ["", *_flow_temp_lines(conn, d), "", *_pack_pointer_lines()]
    lines.append(f"\n_generated_at={now_cn().isoformat()}_")
    _OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    out = _OUTPUTS_DIR / f"intraday_readiness-{d.strftime('%Y%m%d')}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    logger.info(
        f"[intraday_readiness] armed={len(legs)} fired={len(fired)} holds={len(holds)} → {out.name}"
    )
    return {
        "status": "ok",
        "armed": len(legs),
        "fired": len(fired),
        "holdings": len(holds),
        "file": str(out),
    }


#: 就绪包等读数表当前 5 分钟槽落库的上限(秒)· 2026-10-16 同分钟依赖全表扫描:读数表写方 `intraday_readings_job`
#: 与两个就绪包同一秒(09:55 / 13:55)开跑,实测 p90 51 秒、最慢 94 秒(10-1x 日志 283 次)⇒ 包里「读数表最新行」
#: 稳定是上一槽(晚 5 分钟)· 与午盘 rt1000 快照同型(同修法:名义槽没落就重读,有上限,超时照出并写明)
READINGS_SLOT_WAIT_S = 120.0
_READINGS_POLL_S = 5.0


def wait_readings_slot(
    now: datetime, *, wait_s: float = READINGS_SLOT_WAIT_S, poll_s: float = _READINGS_POLL_S
) -> str | None:
    """等读数表 `now` 所在 5 分钟槽落库 · 落了 ⇒ None;等满仍没有 ⇒ 返一句「用的是哪一槽」(读不到表 ⇒ 照出 · 返说明)."""
    import time as _time

    from src.db.pool import db_session

    nominal = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)
    deadline = _time.monotonic() + wait_s
    last: Any = None
    while True:
        try:
            with db_session() as conn:
                row = conn.execute(
                    "SELECT max(ts) AS t FROM intraday_readings_5min WHERE trade_date = %s",
                    (nominal.date(),),
                ).fetchone()
            last = row["t"] if row else None
        except Exception as e:  # noqa: BLE001 · 读不到不挡出包
            return f"读数表槽读取失败 · {type(e).__name__}: {e!s:.80}"
        if last is not None and last >= nominal:
            return None
        if _time.monotonic() >= deadline:
            got = last.astimezone(nominal.tzinfo).strftime("%H:%M") if last is not None else "无"
            return f"⚠️ 读数表 {nominal:%H:%M} 槽 {wait_s:.0f}s 内未落库 ⇒ 包里读数是 {got} 槽(偏旧)"
        _time.sleep(poll_s)


@scheduled_job(
    trigger="cron",
    operation="intraday_readiness",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=9,
    minute=55,  # DEC-234 C4b(2026-09-19):am 槽前移 10:00 ⇒ 包 09:55(原 10:25)
)
def job_intraday_readiness() -> dict[str, Any]:
    """09:55 盘中就绪包(endgame_plan_am 10:00 第 0 步读 · DEC-218 ⑧-5 · DEC-234 C4b 前移)."""
    slot_note = wait_readings_slot(now_cn())
    try:
        out = run_intraday_readiness()
        return {**out, **({"readings_slot_note": slot_note} if slot_note else {})}
    except Exception as e:  # noqa: BLE001 · `#532` ①:包缺席必须可见(软失败 → 飞书),不许只留一行 traceback
        logger.error(f"[intraday_readiness] 就绪包生成失败 · {type(e).__name__}: {e}")
        return {"intraday_readiness_failed": True, "error": f"{type(e).__name__}: {e!s:.200}"}


@scheduled_job(
    trigger="cron",
    operation="ops_desk_readiness",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=9,
    minute=15,
)
def job_ops_desk_readiness() -> dict[str, Any]:
    """09:15 作战台就绪包(盘中作战台两场冷启动上下文)."""
    try:
        return run_ops_desk_readiness()
    except Exception as e:  # noqa: BLE001 · `#532` ①:包缺席必须可见(软失败 → 飞书),不许只留一行 traceback
        logger.error(f"[ops_desk_readiness] 就绪包生成失败 · {type(e).__name__}: {e}")
        return {"ops_desk_readiness_failed": True, "error": f"{type(e).__name__}: {e!s:.200}"}


@scheduled_job(
    trigger="cron",
    operation="endgame_readiness",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=13,
    minute=55,
)
def job_endgame_readiness() -> dict[str, Any]:
    """13:55 尾盘就绪包(endgame_plan 14:00 第 0 步读)."""
    slot_note = wait_readings_slot(now_cn())
    try:
        out = run_endgame_readiness()
        return {**out, **({"readings_slot_note": slot_note} if slot_note else {})}
    except Exception as e:  # noqa: BLE001 · `#532` ①:包缺席必须可见(软失败 → 飞书),不许只留一行 traceback
        logger.error(f"[endgame_readiness] 就绪包生成失败 · {type(e).__name__}: {e}")
        return {"endgame_readiness_failed": True, "error": f"{type(e).__name__}: {e!s:.200}"}
