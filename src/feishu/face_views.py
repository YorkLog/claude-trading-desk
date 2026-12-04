"""四张手机主卡的卡片 2.0 版面(全盘复盘 12-03 · 路 D · 行为表 D-2 表 · 设计稿第 7 部分 4 节的表逐张做).

| 卡 | 第一屏 | 表格 | 折叠 |
|---|---|---|---|
| 晨间底图 | 主线度读数 · 赚亏效应(五亏六赚 · 两种计数 · 亏钱闸)· 多周市道(背景)· 顺势账预算余量 | 前几条线 / 板块 · 每只持仓 | 隔夜事实落对象 · 打法表全文 · 候选池 |
| 研判场线卡首屏 | 主线度 · 最宽线 · 名次留存 | 前几条线与板块的状态与「明天怎样算强 / 坏」 | 三本账候选池 · 市场状态句 |
| 庭结论 | 环境档 · 持仓数 / 只数上限 · 组合热度 | 每仓剧本 · 线级最强票一句论点 | 硬事实 · 段 C 按线复盘 |
| 收盘一页 | 今日盈亏 · 权益 · 中证1000 · 持仓只数与上限 | 第一把尺小柱图 · 指令账 · 放过的主线龙头前排之后 | 机会账全表 · 底线状态 |

- 取数:`market_snapshot`(读库 · 每段一层保存点 · 读挂只少那一格)· 版面函数全是纯函数(用例直接喂数据)。
- 卡的原文行(`info_lines` · 旧卡面那一整段)一字不删进折叠「全部原文行」;数字一律从库里读,没数印「—」不补 0;不印置信度。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from src.core.logging import get_logger
from src.feishu import card_kit as ck

logger = get_logger("feishu")
_CN = timezone(timedelta(hours=8))


def _m(v: Any) -> Mapping[str, Any]:
    return v if isinstance(v, Mapping) else {}


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def _line_name(key: Any) -> str:
    k = str(key or "")
    return k.split(":", 1)[1] if ":" in k else (k or "—")


def _try(conn: Any, out: dict[str, Any], key: str, fn: Any) -> Any:
    try:
        with conn.transaction():
            out[key] = fn()
    except Exception as e:  # noqa: BLE001 · 读挂只少那一格
        out.setdefault("errors", {})[key] = f"{type(e).__name__}: {e!s:.100}"
        out[key] = None
    return out[key]


# ════════════════════════════════════════ 取数 ════════════════════════════════════════


def market_snapshot(
    conn: Any, service_date: date, *, at: datetime | None = None, boards_n: int = 5
) -> dict[str, Any]:
    """服务日的市场三行 + 两张榜(夜里口径 = 服务日前一交易日收盘那一拍;`at` 给了 ⇒ 那一拍)."""
    from src.analytics import env_gear as eg
    from src.analytics.mainline_degree import market_mainline_degree, multiweek
    from src.db.env_gear_store import latest_daily
    from src.feishu.night_base_map import boards_view, close_as_of

    out: dict[str, Any] = {"errors": {}}
    cut = at or _try(conn, out, "close_at", lambda: close_as_of(conn, service_date))
    if cut is None:
        cut = datetime.combine(service_date, time(9, 0), tzinfo=_CN)
    _try(conn, out, "degree", lambda: market_mainline_degree(conn, cut))
    _try(conn, out, "multiweek", lambda: multiweek(conn, cut.date()))
    env = _try(conn, out, "env", lambda: latest_daily(conn, for_trade_date=service_date))
    if env:
        try:
            out["two_counts"] = eg.two_counts(env.get("readings") or None)
        except Exception as e:  # noqa: BLE001
            out["errors"]["two_counts"] = f"{type(e).__name__}"
    _try(conn, out, "boards", lambda: boards_view(conn, cut, n=boards_n))
    return out


def holdings_snapshot(conn: Any, codes: Sequence[str], service_date: date) -> dict[str, Any]:
    """每只持仓:两种止损 · 复核点 · 次日预期表(`night_base_map.holding_exits`)· 篮子(`final_pages_data.baskets_of`)."""
    from src.feishu.final_pages_data import baskets_of
    from src.feishu.night_base_map import holding_exits

    out: dict[str, Any] = {"errors": {}}
    _try(conn, out, "exits", lambda: holding_exits(conn, list(codes), today=service_date))
    _try(conn, out, "baskets", lambda: baskets_of(conn, list(codes), service_date))
    return out


# ════════════════════════════════════════ 共用格子 ════════════════════════════════════════


def tier_word(snap: Mapping[str, Any]) -> str | None:
    return ck.MAINLINE_TIER_ZH.get(str(_m(snap.get("degree")).get("tier") or ""), None)


def market_kpis(snap: Mapping[str, Any], *, room_pct: Any = None) -> list[dict[str, Any]]:
    """市场三行 → 数字格(主线度 · 赚亏效应 · 多周市道〔背景〕· 顺势账预算余量)."""
    from src.analytics import env_gear as eg

    deg = _m(snap.get("degree"))
    env = _m(snap.get("env"))
    w = _m(deg.get("widest"))
    tier = tier_word(snap)
    mw = _m(_m(snap.get("multiweek")).get("readings"))
    c20 = next((v for k, v in mw.items() if "20" in str(k)), None)
    cells = [
        ck.kpi_cell(
            "主线度(读数)",
            tier or "—",
            note=(
                f"最宽 {_line_name(w.get('key'))} · 宽 {w.get('width')}"
                if w.get("key")
                else "最宽线没读到"
            ),
        ),
        ck.kpi_cell(
            "赚亏效应",
            (f"亏 {env.get('loss_n')}/5 · 赚 {env.get('win_n')}/6" if env else "—"),
            note=(
                ("亏钱闸 收盘命中" if env.get("quick_gate_close") else "亏钱闸 没命中")
                + (f" · {snap.get('two_counts')}" if snap.get("two_counts") else "")
                if env
                else "环境档机器锚没读到"
            ),
        ),
        ck.kpi_cell(
            "多周市道(背景)", c20, sign=True, nd=2, unit="%", note="中证1000 20 日 · 只作背景"
        ),
    ]
    if room_pct is not None or env:
        cells.append(
            ck.kpi_cell(
                "顺势账预算余量",
                (rp * 100.0) if (rp := _f(room_pct)) is not None else None,
                nd=0,
                unit="%",
                note=f"机器锚 {eg.gear_label(str(env.get('machine_gear')))}"
                if env.get("machine_gear")
                else None,
            )
        )
    return cells


def board_table(
    snap: Mapping[str, Any], *, title: str = "前几条线 / 板块(强度榜)"
) -> dict[str, Any]:
    rows = []
    for r in _m(_m(snap.get("boards")).get("strength")).get("rows") or []:
        if not isinstance(r, Mapping):
            continue
        st = ck.LINE_STATE_ZH.get(str(r.get("state") or ""), str(r.get("state") or "—"))
        kind = {"cluster": "簇", "board": "板块", "line": "线"}.get(str(r.get("object_kind")), "")
        rows.append(
            [
                f"{r.get('name') or _line_name(r.get('object_key'))}"
                + (f"({kind})" if kind else ""),
                st,
                ck.num_text(r.get("width"), 0),
                ck.num_text(r.get("n_limit_up"), 0),
                ck.num_text(r.get("front_streak"), 0, unit=" 天"),
            ]
        )
    return {
        "table": {
            "title": title,
            "columns": [
                ck.col("对象"),
                ck.col("状态", "status"),
                ck.col("宽度", "md"),
                ck.col("涨停", "md"),
                ck.col("第几天", "md"),
            ],
            "rows": rows,
            "empty": "两张榜这一拍没读到(或没有对象上榜)",
        }
    }


def _expect_text(exp: Any) -> str:
    e = _m(exp)
    bits = []
    for k, zh in (("beat", "超"), ("meet", "符"), ("miss", "不及")):
        v = e.get(k)
        t = v if isinstance(v, str) else (_m(v).get("text") or _m(v).get("do") or "")
        if t:
            bits.append(f"{zh}:{t}")
    return " / ".join(bits) or "—"


def holdings_table(
    codes: Sequence[str],
    hs: Mapping[str, Any],
    names: Mapping[str, Any],
    *,
    title: str = "每只持仓",
) -> dict[str, Any]:
    rows = []
    for c in codes:
        ex = _m(_m(hs.get("exits")).get(c))
        bd = _m(_m(_m(hs.get("baskets")).get(c)).get("daily"))
        st = ck.LINE_STATE_ZH.get(str(bd.get("state") or ""), None) if bd else None
        stops = f"结构 {ck.num_text(_m(ex.get('structure')).get('px'))} · 灾难 {ck.num_text(_m(ex.get('disaster')).get('px'))}"
        rows.append(
            [
                f"{names.get(c) or ''} {c}".strip(),
                st or "—",
                ck.signed_md(bd.get("stock_minus_eq"), 2, unit="pp") if bd else "—",
                _expect_text(ex.get("expect")),
                stops,
            ]
        )
    return {
        "table": {
            "title": title,
            "columns": [
                ck.col("票"),
                ck.col("篮子", "status"),
                ck.col("票对篮子", "md"),
                ck.col("次日预期表三支"),
                ck.col("两条止损"),
            ],
            "rows": rows,
            "empty": "空仓",
        }
    }


def _sub(service: Any, extra: str | None = None) -> str:
    from src.core.time_utils import now_cn

    return f"服务 {service} · 数据截至 {now_cn():%m-%d %H:%M}" + (f" · {extra}" if extra else "")


# ════════════════════════════════════════ 四张卡 ════════════════════════════════════════


def battle_face_view(
    *,
    plan_date: date,
    snap: Mapping[str, Any],
    room_pct: Any,
    codes: Sequence[str],
    hs: Mapping[str, Any],
    names: Mapping[str, Any],
    catalyst_lines: Sequence[str],
    playbook_lines: Sequence[str],
    mechanical: bool,
) -> dict[str, Any]:
    tier = tier_word(snap)
    tags = [w for w in (tier, "机械版" if mechanical else None) if w]
    return {
        "category": "morning",
        "subtitle": _sub(plan_date, "09:00 机械版(哨兵缺席)" if mechanical else "哨兵收工后"),
        "tags": tags,
        "kpis": market_kpis(snap, room_pct=room_pct),
        "blocks": [board_table(snap), holdings_table(codes, hs, names)],
        "folds": [
            {
                "title": "隔夜事实落对象",
                "lines": list(catalyst_lines) or ["(今天没有隔夜事实落对象 · 或没读到)"],
            },
            {"title": "打法表全文", "lines": list(playbook_lines) or ["(没有打法表 · 或没读到)"]},
        ],
        "info_fold": "全部原文行(候选池 · 线卡要点 · 恐慌半仓 · 底线 · 一字不删)",
        "footer": {"source": "晨间底图(0-LLM 骨架)"},
        "overflow_pointer": "这一段超出卡片 30 KB 上限 · 在本地作战面板与 09:15 就绪包(query_object_card · query_battle_plan 现查)",
    }


def mainline_headline_view(
    *,
    court_day: str,
    service_date: Any,
    snap: Mapping[str, Any],
    cards: Sequence[Mapping[str, Any]] | None,
    pools_lines: Sequence[str] = (),
    state_line: str | None = None,
) -> dict[str, Any]:
    from src.feishu.night_base_map import conds_human

    deg = _m(snap.get("degree"))
    w = _m(deg.get("widest"))
    tier = tier_word(snap)
    ret = _f(deg.get("retention"))
    rows = []
    for c in cards or []:
        j = _m(c.get("judgement"))
        cells = _m(c.get("cells"))
        st = ck.LINE_STATE_ZH.get(str(_m(cells.get("line.line_state")).get("v") or ""), None)
        rows.append(
            [
                _line_name(c.get("line_key")) + ("(主攻)" if c.get("attack") else ""),
                st or "—",
                conds_human(j.get("strong_if")) if j.get("strong_if") else "—",
                conds_human(j.get("weak_if"))
                if j.get("weak_if")
                else ("夜里没判" if not j else "—"),
            ]
        )
    return {
        "category": "morning",
        "subtitle": f"庭日 {court_day} · 服务 {service_date or '—'}",
        "tags": [tier] if tier else [],
        "kpis": [
            ck.kpi_cell("主线度", tier or "—"),
            ck.kpi_cell(
                "最宽线",
                _line_name(w.get("key")) if w.get("key") else "—",
                note=(f"宽 {w.get('width')}" if w.get("width") is not None else None),
            ),
            ck.kpi_cell("名次留存", ret * 100.0 if ret is not None else None, nd=0, unit="%"),
        ],
        "blocks": [
            {
                "table": {
                    "title": "前几条线:状态 · 明天怎样算强 / 坏",
                    "columns": [
                        ck.col("线"),
                        ck.col("状态", "status"),
                        ck.col("怎样算强"),
                        ck.col("怎样算坏"),
                    ],
                    "rows": rows,
                    "empty": "今晚没有线卡判断栏(或没读到)",
                }
            },
            board_table(snap, title="板块与线(强度榜)"),
        ],
        "folds": [
            {"title": "三本账候选池", "lines": list(pools_lines) or ["(候选池没读到 · 看全文)"]},
            {"title": "市场状态句", "lines": [state_line or "(研判场没写市场状态句 · 看全文)"]},
        ],
        "info_fold": "全部原文行(一字不删)",
        "footer": {"source": "研判场线卡首屏"},
    }


def council_headline_view(
    *,
    court_day: str,
    plan: Mapping[str, Any] | None,
    hs: Mapping[str, Any],
    names: Mapping[str, Any],
    cap: Mapping[str, Any] | None,
    heat: Any,
    picks: Sequence[Mapping[str, Any]],
    hard_facts: Sequence[str],
    seg_c: Sequence[str],
) -> dict[str, Any]:
    from src.analytics.env_gear import gear_label

    g = str((plan or {}).get("gear_effective") or (plan or {}).get("gear") or "")
    codes = [
        str(h.get("code"))
        for h in (plan or {}).get("holdings_scripts") or []
        if isinstance(h, Mapping) and h.get("code")
    ]
    prow = [
        [
            f"{p.get('name') or ''} {p.get('code') or ''}".strip(),
            _line_name(str(p.get("direction_key") or "").split(" ", 1)[-1]),
            str(p.get("basis") or "—"),
        ]
        for p in picks
    ]
    return {
        "category": "morning",
        "subtitle": f"庭日 {court_day} · 服务 {(plan or {}).get('plan_date') or '—'} · 计划 v{(plan or {}).get('version') or '—'}",
        "tags": [gear_label(g)] if g else [],
        "kpis": [
            ck.kpi_cell("环境档", gear_label(g) if g else "—", note="顺势账的预算表"),
            ck.kpi_cell(
                "持仓 / 只数上限",
                f"{len(codes)} / {(cap or {}).get('n') if (cap or {}).get('n') is not None else '—'}",
            ),
            ck.kpi_cell(
                "组合热度",
                heat if isinstance(heat, str) else (_f(heat)),
                nd=2,
                unit="%" if not isinstance(heat, str) else "",
                note="只印不拦",
            ),
        ],
        "blocks": [
            holdings_table(codes, hs, names, title="每仓剧本"),
            {
                "table": {
                    "title": "线级最强票(一句论点 · 到了重判)",
                    "columns": [ck.col("票"), ck.col("线"), ck.col("论点")],
                    "rows": prow,
                    "empty": "终稿没有线级最强票行",
                }
            },
        ],
        "folds": [
            {"title": "硬事实", "lines": list(hard_facts) or ["(终稿没有硬事实段 · 看全文)"]},
            {"title": "段 C 按线复盘", "lines": list(seg_c) or ["(终稿没有段 C · 看全文)"]},
        ],
        "info_fold": "十秒摘要与作战计划(原文行 · 一字不删)",
        "footer": {"source": "庭结论"},
    }


def close_page_view(
    *,
    d: date,
    floors: Mapping[str, Any],
    equity: Any,
    bench_pct: Any,
    held_n: int | None,
    cap_n: Any,
    ruler: Sequence[Mapping[str, Any]],
    names: Mapping[str, Any],
    directives: Sequence[Mapping[str, Any]],
    opp_lines: Sequence[str],
    floor_line: str,
    line_pass: tuple[int, int] | None,
    passed_after: Sequence[str],
) -> dict[str, Any]:
    groups = [f"{names.get(str(r.get('code'))) or r.get('code')}" for r in ruler]
    vals: dict[tuple[str, str], Any] = {}
    for gname, r in zip(groups, ruler, strict=False):
        vals[(gname, "这笔")] = r.get("ret_pct")
        vals[(gname, "篮子")] = r.get("basket_ret_pct")
        vals[(gname, "中证1000")] = r.get("bench_ret_pct")
    chart = ck.bar_chart(
        groups, ["这笔", "篮子", "中证1000"], vals, title="今日了结的每一笔 vs 篮子 vs 中证1000"
    )
    drows = []
    for r in directives:
        fs = str(r.get("fill_status") or "")
        word = {
            "filled": "已成交",
            "resting": "挂单中",
            "expired_unfilled": "当日未成交",
            "withdrawn": "已撤回",
            "voided": "成交已冲正",
        }.get(fs, fs or "—")
        side = (
            "buy"
            if str(r.get("action") or "")
            in ("buy", "add", "add_50", "add_100", "conditional_buy", "desk_entry", "add_intraday")
            else "sell"
        )
        drows.append(
            [
                f"{names.get(str(r.get('code'))) or ''} {r.get('code')}".strip(),
                ck.side_md(side, "买" if side == "buy" else "卖"),
                word,
                ck.num_text(r.get("fill_price")) if fs == "filled" else "—",
                f"指令 {str(r.get('decision_id') or '')[:8]}",
            ]
        )
    blocks: list[dict[str, Any]] = []
    blocks.append(
        {"chart": chart} if chart else {"note": "第一把尺:今天没有了结的一笔(或尺子还没算)"}
    )
    blocks.append(
        {
            "table": {
                "title": "指令账",
                "columns": [
                    ck.col("票"),
                    ck.col("买卖", "md"),
                    ck.col("状态", "status"),
                    ck.col("成交价", "md"),
                    ck.col("指令"),
                ],
                "rows": drows,
                "empty": "今天没有指令",
            }
        }
    )
    if line_pass is not None:
        blocks.append(
            {
                "md": f"线级放过 **{line_pass[0]}** 条线({line_pass[1]} 行 · 那一行没点任何票 · 按线计 · 不算到成员头上)"
            }
        )
    if passed_after:
        blocks.append(
            {"md": "**放过的主线龙头前排之后怎样**\n" + "\n".join(str(x) for x in passed_after)}
        )
    return {
        "category": "review",
        "subtitle": f"{d} · 数据截至 15:05",
        "tags": [],
        "kpis": [
            ck.kpi_cell(
                "今日盈亏",
                (x * 100.0)
                if (x := _f(floors.get("day_pnl_pct"))) is not None
                else None,  # 底线读数是比值
                sign=True,
                nd=2,
                unit="%",
            ),
            ck.kpi_cell("权益", _f(equity), nd=0, note="元"),
            ck.kpi_cell("中证1000", bench_pct, sign=True, nd=2, unit="%"),
            ck.kpi_cell(
                "持仓 / 只数上限",
                f"{held_n if held_n is not None else '—'} / {cap_n if cap_n is not None else '—'}",
            ),
        ],
        "blocks": blocks,
        "folds": [
            {"title": "机会账全表", "lines": list(opp_lines)},
            {"title": "底线状态", "lines": [floor_line]},
        ],
        "info_fold": "全部原文行(指令明细 · 成交 · 一字不删)",
        "footer": {"source": "收盘一页(15:10 · 0-LLM)"},
        "overflow_pointer": "这一段超出卡片 30 KB 上限 · 在本地作战面板指令账与庭页复盘块",
    }


__all__ = [
    "battle_face_view",
    "board_table",
    "close_page_view",
    "council_headline_view",
    "holdings_snapshot",
    "holdings_table",
    "mainline_headline_view",
    "market_kpis",
    "market_snapshot",
    "tier_word",
]
