"""执行官快审包(DEC-289 P8 / W18 · 2026-10-16)· 一次调用看全一只票能不能买、买在哪、买多少 · 只读.

⚠️ DEC-289 钦定(2026-10-16)· 发现与核对归机器,判断归执行官 · 详见 docs/decisions/DEC-289-*.md

## 为什么

盘中一条线突然放量拉升,执行官要在几分钟内判线内哪只能买 —— 原来要逐工具查十几次(红旗 · 快核 · 博弈 · 点火 · 主驱动 · 价位),
查完最好的买点已经过了(10-16 军民融合 6 → 17 家涨停,纪要一路「只记」)。本包把**机器能核的全部事实**一次摆齐:

| 段 | 内容 | 来源 |
|---|---|---|
| floors | 红旗 hard · 停牌 · 「买 1 手」快核试算(钱 · 持仓数 · 档位 · 停手线 …) | `redflag_gate` · `desk_floors` · `quick_check` |
| plan | 所属线(唯一取法 `homes_asof` · 当天裁定当下生效 · DEC-338 起不再判清单 / 梯队内外) | `home_line.homes_asof` |
| clock | 点火日 · 距点火 · 价离点火位 · 突破腿资格(B 类先验 · 读数) | `ignition.entry_context` |
| money | 20 日买方 / 卖方 · 强手成本带 · 散户接盘度(带覆盖 · 最旧分项日)· **盘中量化活跃度 + 当日全宇宙分位** · **主体画像 + 同类前瞻校准 T+5**(2026-10-20 · #983)· 一致看多形态 + 失效信号 · 读法注 | `stock_game_state_daily` · `chip_persona_daily` · `forward_calibration_daily` · `stock_consensus_daily` |
| driver | 主驱动板块 · ρ / β | `stock_main_driver_daily` |
| line_state | 缝合主线簇相位 + 主驱动板块双轴态 ⇒ 机器读数「不在退潮 / 退潮·板块弱 / 读不到」(推翻协议 line_state 引它 · DEC-292) | `board_lifecycle.line_state_reading` |
| price | 夜价 ‖ 现价(甜点 · 确认 · 支撑 · 止损锚候选 · 几个 ATR · 是否窄于下限) | `stock_structure_price` |
| elastic | 板幅 · 流通市值 · ATR20 · 日均成交额 | `board_rules` · `daily_basic_daily` · `exit_liquidity` |
| sizing | 按「最近一档止损锚」或 A 类下限算的以损定仓目标(全额 · 新主线首笔比例已随 DEC-338 退役) | `position_sizing` |
| research | 研究层视图:在哪条研究链(key_stocks 口径)· 档位 / 生命周期 · 角色 · 研究四价 · 该线最强票 · 最近分链文件 · 研判场持仓提示(2026-10-18 · 研究 → 盘中新线接缝) | `research_view` |

每段读不到就如实标 `missing`(不猜 · 不编);本包**不出买卖结论**。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("db")


def _one(conn: Any, sql: str, params: tuple | dict) -> dict[str, Any] | None:
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        r = cur.fetchone()
    return dict(r) if r else None


def _all(conn: Any, sql: str, params: tuple | dict) -> list[dict[str, Any]]:
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _safe(label: str, fn: Any, missing: list[str]) -> Any:
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 · 一段读不到只少这一段
        missing.append(f"{label}:{type(e).__name__}")
        logger.warning(f"desk_quick_review · {label} 读失败 · {type(e).__name__}: {e!s:.120}")
        return None


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


#: money 段读法注(2026-10-20 · #983 作战台数据缺口盘点 §2)· 单一出处,读口 description 不另抄
MONEY_NOTES: tuple[str, ...] = (
    "quant_participation = 盘中量化交易活跃度(当日 1 分钟形态:上影频率 · 回归分时均价半衰期 · 尾盘占比 · 分钟额均匀度)"
    "· 高 = 盘中噪声多是算法单;persona.quant = 量化**持仓 / 控盘**画像分(龙虎榜量化席位 · 高换手低波动 · 小微盘暴露)"
    "—— 两个数回答不同的问题,一高一低不矛盾,别拿一个否定另一个",
    "按单子大小分档的日频净额(L2 `l2_flow` 小+中 vs 大+特大)两侧严格镜像:中小单净额 ≡ −大单净额,是同一批成交的两面,只算一条证据",
    "retail_absorb_score 带 coverage 与最旧分项日(股东户数分项按季更新 · 可能近两个月前)—— 饱和分项撑起的高分不是当下读数",
)


def pctile_of(x: float | None, universe: list[float]) -> float | None:
    """x 在当日全宇宙里的分位(0~1 · 纯函数)· x 或宇宙缺 ⇒ None."""
    vals = [v for v in universe if v is not None]
    if x is None or not vals:
        return None
    return round(sum(1 for v in vals if v < x) / len(vals), 3)


def absorb_freshness(parts: Any, as_of: Any) -> dict[str, Any]:
    """散户接盘度的覆盖与最旧分项日(纯函数)· 户数分项读 `as_of.holders_count`."""
    cov = parts.get("coverage") if isinstance(parts, dict) else None
    oldest = as_of.get("holders_count") if isinstance(as_of, dict) else None
    return {"coverage": cov, "holders_as_of": oldest}


def elastic_block(
    basic: dict[str, Any] | None,
    *,
    board_pct: Any,
    atr20_pct: float | None,
    beta_to_driver: float | None,
) -> dict[str, Any]:
    """elastic 段(纯函数)· 🔴 W1b(2026-11-23):把 daily_basic 那一行的数据日带回来(`data_date` · 原来 SQL 取了却丢掉),
    读口据此判陈旧(`block_meta.elastic`);没有 daily_basic 行 ⇒ `data_date=None`(流通市值 / 换手两格缺,不是 0)."""
    td: Any = None if basic is None else basic.get("trade_date")
    dd: str | None = None
    if td is not None:
        dd = td.isoformat()[:10] if hasattr(td, "isoformat") else str(td)[:10]
    return {
        "board_pct": board_pct,
        "circ_mv_yi": None if basic is None else _f(basic.get("circ_mv_yi")),
        "turnover_rate": None if basic is None else _f(basic.get("turnover_rate")),
        "atr20_pct": atr20_pct,
        "beta_to_driver": beta_to_driver,
        "data_date": dd,
    }


def _home_at(as_of: date) -> Any:
    """归属按哪一刻认:当天 ⇒ 此刻(北京);往日 ⇒ 那天收盘 15:00(北京)."""
    from datetime import datetime, time

    from src.core.time_utils import now_cn

    n = now_cn()
    if as_of == n.date():
        return n
    return datetime.combine(as_of, time(15, 0), tzinfo=n.tzinfo)


# rule:redflag.hard_no_bet
def review_one(
    conn: Any,
    code: str,
    as_of: date,
    plan: dict[str, Any] | None,
    research: dict[str, Any] | None = None,
    rot_sells: Any = None,
    *,
    floors_only: bool = False,
    quote_fn: Any = None,
) -> dict[str, Any]:
    """一只票的快速复核(只摆事实 · 不出结论)· `floors_only=True` ⇒ 只出名字与底线那一段(红旗 · 「买 1 手」快核试算)就返回
    (12-03 B-3:战术事件给范围里出了买点的票分「候选不合格」与「今天装不下」两桶时调它 —— 与写口闸门 18 / 快核同一个判据,
    不另写一份)· `quote_fn` = 试算装上下文时取行情的口(调用方手里已有这一拍的行情 ⇒ 不再逐只打实时口)."""
    from src.core.board_rules import limit_pct
    from src.db.ignition import entry_context
    from src.db.redflag_gate import read_redflags, redflag_verdict

    missing: list[str] = []
    out: dict[str, Any] = {"code": code}
    name_row = _safe(
        "name", lambda: _one(conn, "SELECT name FROM stocks WHERE code = %s", (code,)), missing
    )
    out["name"] = (name_row or {}).get("name")

    # ── floors ──
    rf = _safe("redflag", lambda: redflag_verdict(read_redflags(conn, code, today=as_of)), missing)
    trial = _safe("quick_check", lambda: _trial(conn, code, rot_sells, quote_fn), missing)
    out["floors"] = {
        "red_flag": None if rf is None else (rf.code or "clean"),
        "red_flag_hard": None if rf is None else [h.get("flag_id") for h in rf.hard_hits],
        # 12-03 B-3:硬旗命中行原样(哪面旗 · 依据 · 退市 / ST / 净资产为负的人话由读方按 detail 认)
        "red_flag_hard_detail": None
        if rf is None
        else [{"flag_id": h.get("flag_id"), "detail": h.get("detail")} for h in rf.hard_hits],
        # 🔴 DEC-341 · 五面旗四态 · 缺数据要作答的硬旗 · 命中的必答读数(买入时带 flag_answers · 写口闸门 18 核)
        "red_flag_states": None if rf is None else rf.states,
        "red_flag_missing": None if rf is None else list(rf.missing),
        "red_flag_must_answer": None
        if rf is None
        else [str(h.get("flag_id")) for h in rf.must_answer],
        "quick_check_trial": trial,
    }
    if floors_only:
        out["missing"] = missing
        return out
    # ── 所属线(DEC-338 · W4d 第 11 组:清单 / 梯队内外判定随夜里买单退场;所属线唯一取法 `home_line.homes_asof`
    #    · 执行官当天的裁定当下生效 · 与快核的线状态 / 同线计数同一个函数 · 不再按计划落库那一份或现算另起一套)──
    from src.db.desk_floors import home_line_of

    _home = _safe("home_line", lambda: home_line_of(conn, code, _home_at(as_of)), missing)
    out["plan"] = {
        "line_key": None if _home is None else _home[0],
        "line_name": None if _home is None else _home[1],
        "line_key_basis": "homes_asof",
    }
    # ── clock(B 类先验 · 读数)──
    ctx = _safe("ignition", lambda: entry_context(conn, code, as_of), missing)
    if ctx is not None:
        bq_v, bq_why = ctx.breakout()
        out["clock"] = {
            "ignition_date": ctx.ignition_date,
            "dist_td": ctx.dist_ignition_td,
            "source": ctx.ignition.source,
            "price_vs_ignition_pct": None
            if ctx.price_vs_ignition_pct is None
            else round(ctx.price_vs_ignition_pct, 2),
            "breakout_quality": bq_v,
            "breakout_why": bq_why,
            "note": "突破资格是 B 类默认先验(DEC-289 P6 · 推翻走 override_of + ≥2 类结构读数);距点火 / 离点火位是必答读数、不必推翻(DEC-298)",
        }
        if ctx.ignition_date is not None:
            from src.db.pre_ignition_footprint import READING_NOTE, load_footprints

            def _fp() -> Any:
                with conn.transaction():  # 保存点:读失败不污染后面各段的连接
                    return load_footprints(conn, {code: ctx.ignition_date}).get(code)

            fp = _safe("pre_ignition_footprint", _fp, missing)
            out["clock"]["pre_ignition_footprint"] = None if fp is None else fp.compact()
            out["clock"]["pre_ignition_footprint_note"] = READING_NOTE
    # ── money ──
    g = _safe(
        "game",
        lambda: _one(
            conn,
            "SELECT trade_date, buyer_20d, seller_20d, strong_cost_lo, strong_cost_hi, px_vs_strong_cost_pct, "
            # 0322 · 筹码均价带与真强手带分开(用户2026-10-30 · 强手列没有真来源 = NULL · 不是缺数)
            "chip_cost_lo, chip_cost_hi, px_vs_chip_cost_pct, "
            "retail_absorb_score, retail_absorb_delta, retail_absorb_parts, as_of, quant_participation, quant_parts, "
            # #983 ③④⑤(2026-10-20):20 日身份净额五路 · 被动盘当日 / 20 日 · 有效换手 60 日分位 · 融资买入占比与分位
            "identity_net_yuan, passive_flow_yuan, passive_flow_20d_yuan, eff_turnover_pctile_60d, "
            "margin_buy_share, margin_buy_share_pctile_60d, "
            # 2026-11-12 · ⑦b 上方套牢:模型 +5% / +10% 与近 20 日上方 10% 区间真实成交换手并排(只印不否决)
            "overhead_chip_pct_5, overhead_chip_pct_10, "
            "jsonb_build_object('overhead_check', sig_basis -> 'overhead_check') AS sig_basis "
            "FROM stock_game_state_daily WHERE code = %s AND trade_date <= %s "
            "ORDER BY trade_date DESC LIMIT 1",
            (code, as_of),
        ),
        missing,
    )
    if g is not None:
        # 2026-10-20 · #983:盘中量化活跃度 + 当日全宇宙分位 · 散户接盘度的覆盖与最旧分项日
        g["retail_absorb_freshness"] = absorb_freshness(
            g.pop("retail_absorb_parts", None), g.pop("as_of", None)
        )
        # 2026-11-12 · ⑦b 筹码模型可能低估上方套牢 ⇒ 一句带两数的提示(与证据包深页博弈行同一句 · 只印不否决)
        from src.fetch.game_state_lines import overhead_understate_note

        sb = g.pop("sig_basis", None)
        chk = (sb or {}).get("overhead_check") if isinstance(sb, dict) else None
        g["overhead_real_turn_10_pct"] = (
            chk.get("real_turn_10_pct") if isinstance(chk, dict) else None
        )
        g["overhead_understate"] = overhead_understate_note({"sig_basis": sb}) or None
        qp = g.pop("quant_parts", None) or {}
        g["quant_coverage"] = qp.get("coverage") if isinstance(qp, dict) else None
        if g.get("quant_participation") is not None:
            uni = _safe(
                "quant_universe",
                lambda: [
                    float(r["q"])
                    for r in _all(
                        conn,
                        "SELECT quant_participation AS q FROM stock_game_state_daily "
                        "WHERE trade_date = %s AND quant_participation IS NOT NULL",
                        (g["trade_date"],),
                    )
                ],
                missing,
            )
            g["quant_universe_pctile"] = pctile_of(_f(g["quant_participation"]), uni or [])
    persona = _safe(
        "persona",
        lambda: _one(
            conn,
            "SELECT trade_date, label, retail, hotmoney, inst, quant, nt FROM chip_persona_daily "
            "WHERE code = %s AND trade_date <= %s ORDER BY trade_date DESC LIMIT 1",
            (code, as_of),
        ),
        missing,
    )
    if persona is not None and persona.get("label"):
        from src.fetch.forward_calibration_job import render_calibration_badge

        persona["t5_badge"] = _safe(
            "persona_calibration",
            lambda: render_calibration_badge(
                conn, as_of, "persona_label", str(persona["label"]), empty_text="同类无校准读数"
            ),
            missing,
        )
    cs = _safe(
        "consensus",
        lambda: _one(
            conn,
            "SELECT trade_date, form, form_basis, fail_signals, fail_hits FROM stock_consensus_daily "
            "WHERE code = %s AND trade_date <= %s ORDER BY trade_date DESC LIMIT 1",
            (code, as_of),
        ),
        missing,
    )
    out["money"] = {"game": g, "persona": persona, "consensus": cs, "notes": list(MONEY_NOTES)}
    # ── driver ──
    out["driver"] = _safe(
        "driver",
        lambda: _one(
            conn,
            "SELECT trade_date, has_driver, source, driver_name, rho, beta, n_days FROM stock_main_driver_daily "
            "WHERE code = %s AND trade_date <= %s ORDER BY trade_date DESC LIMIT 1",
            (code, as_of),
        ),
        missing,
    )
    # ── 🔴 DEC-292 · 线状态(机器读数):缝合主线簇相位 + 主驱动板块双轴态 ⇒ 推翻协议「不在退潮」引它 ──
    out["line_state"] = _safe(
        "line_state",
        lambda: __import__(
            "src.db.board_lifecycle", fromlist=["line_state_reading"]
        ).line_state_reading(conn, as_of, code),
        missing,
    )
    # ── price(夜价 ‖ 现价)──
    night = _safe(
        "structure_night",
        lambda: _one(
            conn,
            "SELECT trade_date, sweet_price, sweet_anchor_kind, confirm_price, supports, stop_anchors, atr20_pct "
            "FROM stock_structure_price WHERE code = %s AND asof_kind = 'night' ORDER BY asof DESC LIMIT 1",
            (code,),
        ),
        missing,
    )
    live = _safe(
        "structure_live",
        lambda: _one(
            conn,
            "SELECT asof, sweet_price, sweet_anchor_kind, confirm_price, supports, stop_anchors "
            "FROM stock_structure_price WHERE code = %s AND asof_kind = 'live' AND trade_date = %s ORDER BY asof DESC LIMIT 1",
            (code, as_of),
        ),
        missing,
    )
    out["price"] = {"night": night, "live": live}
    # ── elastic ──
    basic = _safe(
        "daily_basic",
        lambda: _one(
            conn,
            "SELECT trade_date, circ_mv_yi, turnover_rate FROM daily_basic_daily WHERE code = %s AND trade_date <= %s "
            "ORDER BY trade_date DESC LIMIT 1",
            (code, as_of),
        ),
        missing,
    )
    atr = _f((night or {}).get("atr20_pct"))
    out["elastic"] = elastic_block(
        basic,
        board_pct=_safe("board", lambda: limit_pct(code, out.get("name"), as_of), missing),
        atr20_pct=atr,
        beta_to_driver=None if not out["driver"] else _f(out["driver"].get("beta")),
    )
    # ── sizing(机器算 · 不手算)──
    out["sizing"] = _sizing(live or night, atr)
    # ── research(研究层视图 · 2026-10-18 · DESIGN-2026-10-18-research-to-trade §6 B)──
    if research is None:
        from src.db.research_view import research_view

        research = _safe("research", lambda: research_view(conn, [code], as_of).get(code), missing)
    out["research"] = research
    out["missing"] = missing
    return out


# rule:sizing.risk_budget_only
# rule:stop.floor_atr
# rule:desk.line_new_first(DEC-338 退场:首笔比例一列已删 · 执行点留给文本主包删)
def _sizing(px: dict[str, Any] | None, atr20_pct: float | None) -> dict[str, Any] | None:
    """按「现价之下最近一档止损锚」与 A 类下限两种止损各算一次以损定仓上限(读数 · 实际以指令里的止损为准)."""
    from src.analytics.position_sizing import compute_position_size
    from src.analytics.volatility import disaster_width_pct, min_stop_distance_pct

    if not px:
        return None
    stops = [s for s in (px.get("stop_anchors") or []) if s.get("dist_pct")]
    if not stops:
        return None
    # 🔴 DEC-341:股数上限按**灾难止损的宽度**算 = max(2 × ATR 下限, 这档结构止损的宽度 + 余量)· 与写口同一个取口
    #    (`volatility.disaster_width_pct` · `desk_act._sizing_stop_width`)—— 试算给的上限要和真下单时快核算的是同一个数
    floor_pct = min_stop_distance_pct(atr20_pct)
    rows = []
    for s in stops[:3]:
        d = float(s["dist_pct"])
        # 窄不窄以夜价表的 `below_floor` 为准(与 `structure_price` 同一判据 · `atr_floor` 锚本身就在下限上);
        # 缺这格才回退到宽度比较(差不到 0.01pp = 取整误差,不算窄)
        bf = s.get("below_floor")
        widened = bool(bf) if isinstance(bf, bool) else floor_pct - d > 0.01
        w = disaster_width_pct(d, atr20_pct)
        eff = float(w["width_pct"])
        r = compute_position_size(rr=None, stop_distance_pct=eff)
        solo = r.solo_size if r.solo_size is not None else r.size
        rows.append(
            {
                "stop_kind": s.get("kind"),
                "stop_price": s.get("price"),
                "atr_mult": s.get("atr_mult"),
                "below_floor": s.get("below_floor"),
                "effective_dist_pct": round(eff, 2),
                "widened_to_floor": widened,
                "sizing_binding": w["binding"],
                "target_pct": solo,
            }
        )
    return {"by_stop": rows, "atr20_pct": atr20_pct}


def _trial(conn: Any, code: str, rot_sells: Any = None, quote_fn: Any = None) -> dict[str, Any]:
    """买 1 手试算快核 · `rot_sells` = 取今天可配对换仓卖单的无参函数(一次 quick_review 只取一次)· None ⇒ 不试换仓 ·
    `quote_fn` = 装上下文取行情的口(None ⇒ 实时口)."""
    from src.core.quick_check import OrderIntent, quick_check
    from src.db.desk_act import rotation_trial
    from src.db.desk_floors import load_context

    ctx = load_context(conn, code=code, quote_fn=quote_fn)
    px = (ctx.quote or {}).get("price")
    lot = 200 if code.startswith(("688", "689")) else 100
    intent = OrderIntent(
        code=code,
        side="buy",
        shares=lot,
        price=px,
        voice="ai",
        has_stop=True,
    )
    r = quick_check(intent, ctx)
    d = r.as_dict()
    out = {"ok": d.get("ok"), "fails": d.get("fails"), "price": px}
    # rule:desk.rotation_exempt · 撞上持仓数 / 档位 / 停手线 ⇒ 按今天可配对的换仓卖单再试(与 query_battle_plan 试算同一函数)
    if not r.ok and rot_sells is not None:
        try:
            rt = rotation_trial(intent, ctx, r, rot_sells())
        except Exception as e:  # noqa: BLE001 · 换仓试算失败只标 · 原试算照留
            rt = {"ok": None, "why": f"换仓试算失败 · {type(e).__name__}: {e!s:.100}"}
        if rt is not None:
            out["rotation_trial"] = rt
    return out


def quick_review(conn: Any, codes: list[str], as_of: date) -> dict[str, Any]:
    from src.db.battle_plan import read_plan

    plan = None
    try:
        plan = read_plan(conn, as_of)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"desk_quick_review · 作战计划读失败 · {type(e).__name__}: {e!s:.100}")
    codes = [str(c) for c in codes[:12]]
    _sells: list[list[dict[str, Any]]] = []

    def _rot_sells() -> list[dict[str, Any]]:
        if not _sells:
            from src.db.desk_act import rotation_sells_for_trial

            _sells.append(rotation_sells_for_trial(conn, as_of))
        return _sells[0]

    rv: dict[str, Any] = {}
    try:
        from src.db.research_view import research_view

        rv = research_view(conn, codes, as_of)  # 一次读终稿 + 方向库,不逐只重读
    except Exception as e:  # noqa: BLE001 · 研究块读不到 ⇒ 逐只退回单读(那里会标 missing)
        logger.warning(f"desk_quick_review · 研究层视图读失败 · {type(e).__name__}: {e!s:.100}")
    return {
        "as_of": as_of.isoformat(),
        "has_plan": plan is not None,
        "codes": [review_one(conn, c, as_of, plan, rv.get(c), _rot_sells) for c in codes],
        "note": "只摆事实不出结论 · 距点火 / 突破资格 / 追高是读数 · 买不买、买在哪、止损在哪、用上限的几成归执行官(desk.full_discretion)",
    }
