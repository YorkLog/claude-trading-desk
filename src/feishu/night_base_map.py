"""夜里底图的读法(W7b 展示面换对象 · 2026-11-23 · 只读 · 0-LLM · DEC-338).

夜里不再出买单(DEC-338):夜里留给白天的是**底图** —— 环境档(顺势账预算)· 持仓剧本(计划行 `battle_plan_daily`)·
夜版账户卡的恐慌半仓一格(`account.panic_half` · 上一交易日尾盘按恐慌格买了一半的宽基)·
四张对象卡的机器栏(`object_card_night` · W3)· 线卡 / 票卡的判断栏(`card_judgement` · 研判场线席 / 庭 · 票卡的复核点 `review_point`)· 打法表(`playbook_versions` · 派工单 D)· 落对象(`catalyst_disposals`)·
次日收盘后的夜里结算(`card_judgement.settlement` · `night_settlement`)。

本模块是推送面(晨间底图卡 · 研判场首屏卡 · 庭首屏卡 · 庭页 · 研判场页)读这些对象的**唯一一处**:
- `night_form` —— 夜里产物是哪一种形态(W0-SPEC §3 行为表二:齐 / 缺判断栏 / 缺持仓剧本 / 机器底图也缺 / 带恐慌半仓;
  研判场、庭、哨兵各自缺席是独立的格子,不合并成一个总开关 ⇒ 返回逐项标签,不是一个字);
- `line_cards` —— 线卡(机器栏 + 判断栏 · 判断栏没有 ⇒ `judgement=None`,读方印「机器底图 · 夜里没判」);
- `cell_text` · `cond_text` —— 读数格与机器可判条件的一句人话(**缺位不画成 0 或空白**:按读数格的缺失语义写,带截点);
  `cond_human` —— 给用户的两张卡上的条件句:读数字典人话名代替键(`封板家数 ≥ 12 @10:00` · 盯盘报告 2026-11-24 F8)。

每个读函数失败只抛给调用方(调用方各自兜底印「读取失败」· 不画成 0 条);不写库、不推卡、不判断。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

#: 读数格的缺失语义 → 中文(`handoff_registry.MISSING_SEMANTICS` 去掉 true_zero · 与 `query_object_card` 说明同一组词)
MISSING_ZH: dict[str, str] = {
    "not_collected": "没采到",
    "not_applicable": "不适用",
    "no_event": "没发生",
    "unknown": "判不出",
}
#: 线内角色(判断栏 `roles[].role` · 成员表 `role`)
ROLE_ZH: dict[str, str] = {
    "leader": "龙头",
    "front": "前排",
    "core": "中军",
    "follower": "跟风",
    "catch_up": "补涨",
}
#: 线状态(`line_tick_5min.line_state`)→ 中文 · 与 `line_pulse.LINE_STATE_CN` 同词(单测钉住几处一致)
#: 🔴 2026-11-24(盯盘报告 F8 同批):原键是 normal / pending / distribute / reclaim,而线表写的是 ok / pending_split /
#:    distribute_confirmed / unknown ⇒ 晨间底图卡机器栏一直原样印 `pending_split`
LINE_STATE_ZH: dict[str, str] = {
    "ok": "正常",
    "pending_split": "待分流",
    "distribute_confirmed": "派发确认",
    "unknown": "判不出",
}
#: 条件句的比较符 → 卡面写法(F8 · 给用户的卡)
OP_ZH: dict[str, str] = {">=": "≥", "<=": "≤", ">": ">", "<": "<", "==": "=", "!=": "≠"}
#: 没有判断栏的线卡在卡面 / 页面上的说法(B2 派工单原词)
NO_JUDGEMENT_TEXT = "机器底图 · 夜里没判"
#: 判断栏整格缺(读口 `judgement_missing` 同词 · `object_cards.JUDGEMENT_MISSING_TEXT`)
JUDGEMENT_MISSING_TEXT = "夜里判断缺"


# ════════════════════════════════════ 读数格 · 条件 → 一句人话 ════════════════════════════════════


def _num_txt(v: Any) -> str:
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def cell_text(c: Mapping[str, Any] | None, *, with_asof: bool = False) -> str:
    """读数格 → 文本(纯函数):有值印值(百分比单位带 %);`v=None` ⇒ 缺失语义中文 + 原因(不画成 0 或空白);陈旧另标.

    格不存在(这张卡没有这一格)⇒「没采到(卡上没有这一格)」。
    """
    if not isinstance(c, Mapping):
        return "没采到(卡上没有这一格)"
    v = c.get("v")
    unit = str(c.get("unit") or "")
    if v is None:
        miss = MISSING_ZH.get(str(c.get("missing") or ""), "判不出")
        note = str(c.get("note") or "").strip()
        txt = f"{miss}({note})" if note else miss
    elif isinstance(v, list):
        txt = " / ".join(_num_txt(x) for x in v) or "空"
    else:
        txt = _num_txt(v) + ("%" if unit in ("pct_0_100",) else "")
    if c.get("stale"):
        txt += f"(陈旧 · 数据日 {c.get('data_date') or '—'})"
    if with_asof and c.get("as_of"):
        txt += f" @{str(c.get('as_of'))[11:16]}"
    return txt


def cond_text(c: Any) -> str:
    """一条编好的机器可判条件(`card_judgement.compile_condition` 的结构)→ 原句;旧形状是串 ⇒ 原样."""
    if isinstance(c, Mapping):
        t = str(c.get("text") or "").strip()
        if t:
            return t
        at = f" @{c['at']}" if c.get("at") else ""
        return f"{c.get('key')} {c.get('op')} {c.get('value')}{at}"
    return str(c or "").strip() or "—"


def _state_value_zh(key: str) -> Mapping[str, str]:
    """状态词键的值 → 中文(现有代码里的人话名 · 没有的键返空表 ⇒ 值原样印)."""
    from src.desk_panel.lines import BUYABILITY_ZH, HOME_BASIS_ZH, LEADER_STATE_ZH

    return {
        "line.line_state": LINE_STATE_ZH,
        "line.leader_state": LEADER_STATE_ZH,
        "stock.buyability": BUYABILITY_ZH,
        "stock.home_basis": HOME_BASIS_ZH,
        "stock.role": ROLE_ZH,
    }.get(key, {})


def cond_human(c: Any) -> str:
    """一条编好的条件 → 给用户读的一句(略)(盯盘报告 2026-11-24 F8 · 键不上卡).

    键换成读数字典的 `name`(`line.n_sealed >= 12 @10:00` ⇒ `封板家数 ≥ 12 @10:00`);百分数键值带 %;真假写 是 / 否;
    状态词值用现有的人话名(`_state_value_zh` · 没有的原样印);线键值去掉 `reason:` 前缀;代码键值照印 6 位码。
    不是编好的完整结构(旧形状是串 · 只带 `text` · 缺 `op` / `value`)⇒ 先按写口同一个编译器 `card_judgement.compile_condition`
    把原句编一次再印;编不成 / 字典里查不到这个键 / 没有 name ⇒ 退回原句 `cond_text`(不编造人话名)。
    只改卡面,落库的判断栏一字不动。
    """
    if not (isinstance(c, Mapping) and c.get("key") and c.get("op") and "value" in c):
        raw = cond_text(c)
        try:
            from src.db.card_judgement import compile_condition

            c = compile_condition(raw)
        except Exception:  # noqa: BLE001 · 编不成 ⇒ 原句照印
            return raw
    key = str(c["key"])
    try:
        from src.core import reading_dictionary as rd

        name = str((rd.reading(key) or {}).get("name") or "").strip()
    except Exception:  # noqa: BLE001 · 字典读不出 ⇒ 退回原句,不毁卡
        name = ""
    if not name:
        return cond_text(c)
    op = OP_ZH.get(str(c.get("op") or ""), str(c.get("op") or ""))
    v = c.get("value")
    unit = str(c.get("unit") or "")
    if isinstance(v, bool):
        val = "是" if v else "否"
    elif isinstance(v, str):
        # 线键值去掉 `reason:` 前缀;状态词换人话名(代码键的 6 位码在表里查不到 ⇒ 原样)
        val = v[len("reason:") :] if v.startswith("reason:") else _state_value_zh(key).get(v, v)
    else:
        val = _num_txt(v) + ("%" if unit == "pct_0_100" else "")
    at = f" @{c['at']}" if c.get("at") else ""
    return f"{name} {op} {val}{at}"


def conds_human(xs: Any, *, sep: str = " ∣ ") -> str:
    items = [cond_human(x) for x in (xs if isinstance(xs, list | tuple) else [xs] if xs else [])]
    return sep.join(i for i in items if i) or "—"


def _q(conn: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _day(v: Any) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def held_codes(conn: Any) -> list[str]:
    """主账户当前持仓的票码(与快核 / 账户卡同一张 `holdings` 表)."""
    rows = _q(
        conn,
        "SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL AND account_id = 'main' ORDER BY code",
        (),
    )
    return [str(r["code"]) for r in rows]


def base_map_cards(conn: Any, service_date: date) -> dict[str, int]:
    """`object_card_night` 服务这一天的四类卡各几张(没有 ⇒ 0)."""
    rows = _q(
        conn,
        "SELECT kind, count(*) AS n FROM object_card_night WHERE service_date = %s GROUP BY kind",
        (service_date,),
    )
    out = {"account": 0, "market": 0, "line": 0, "stock": 0}
    for r in rows:
        out[str(r["kind"])] = int(r["n"] or 0)
    return out


def judgement_counts(conn: Any, service_date: date) -> dict[str, int]:
    """判断栏服务这一天:线卡几条(其中主攻几条)· 票卡几条."""
    rows = _q(
        conn,
        "SELECT kind, count(*) AS n, count(*) FILTER (WHERE (fields->>'attack')::boolean IS TRUE) AS n_attack "
        "FROM card_judgement WHERE service_date = %s GROUP BY kind",
        (service_date,),
    )
    out = {"line": 0, "line_attack": 0, "stock": 0}
    for r in rows:
        if r["kind"] == "line":
            out["line"] = int(r["n"] or 0)
            out["line_attack"] = int(r["n_attack"] or 0)
        elif r["kind"] == "stock":
            out["stock"] = int(r["n"] or 0)
    return out


def night_form(
    conn: Any,
    service_date: date,
    *,
    plan: Mapping[str, Any] | None,
    holdings: Iterable[str] | None = None,
) -> dict[str, Any]:
    """夜里产物的形态(W0-SPEC §3 · 行为表二)· 逐项独立判(研判场 / 庭 / 哨兵各自缺席是独立的格子):

    - `has_plan`:当日计划行在(庭的那一半);`gear_source`:有效档的来历(`court` 庭定 / `machine_anchor` 机器锚 / None 都读不到);
    - `judged_lines` / `attack_lines`:线卡判断栏几条 / 其中主攻几条(研判场那一半);
    - `base_cards`:机器底图四类卡各几张(`object_card_night` · 一张都没有 = 机器底图也缺);
    - `scripts`:每只持仓的剧本日期(`desk_floors.holding_scripts_asof` · 往回至多 5 个交易日 · 与快核同一个函数)·
      `no_script`:往回也找不到剧本的持仓;`fallback_script`:用的是之前那一份的持仓;
    - `panic_half`:夜版账户卡 `account.panic_half` 那一格(上一交易日尾盘按恐慌格买了一半、此刻还持有的宽基 · 空列表 = 没有 ·
      读不到 ⇒ None,`panic_half_why` 写原因)· 计划行的旧列 `panic_legs` 不再读(DEC-341 写口已停收);
    - `tags`:形态标签(齐 / 缺判断栏 / 缺持仓剧本 / 只有机器底图 / 机器底图也缺 / 带恐慌半仓)· `text`:卡面一句。
    """
    from src.analytics.env_gear import gear_label
    from src.db.desk_floors import effective_gear_of, holding_scripts_asof, machine_anchor_row

    codes = sorted({str(c) for c in (holdings if holdings is not None else held_codes(conn))})
    anchor = machine_anchor_row(conn, service_date)
    gear, gear_src = effective_gear_of(dict(plan) if plan else None, anchor)
    jc = judgement_counts(conn, service_date)
    cards = base_map_cards(conn, service_date)
    scripts, _any = holding_scripts_asof(conn, codes, service_date) if codes else ({}, False)
    no_script = [c for c in codes if c not in scripts]
    fallback = {c: v["plan_date"] for c, v in scripts.items() if v.get("fallback")}
    # 恐慌半仓:夜版账户卡那一格(主会话 2026-11-27 · `account.panic_legs` 退役 ⇒ `account.panic_half`)· 读坏只少这一格
    try:
        with conn.transaction():
            panic, panic_why = panic_half_of(account_night_cells(conn, service_date))
    except Exception as e:  # noqa: BLE001 · 账户卡读不到 ⇒ 这一格写原因(不画成「没有」)
        panic, panic_why = None, f"账户卡读取失败({type(e).__name__})"
    base_missing = not any(cards.values())
    tags: list[str] = []
    if plan and jc["line"] and not no_script and not fallback and not base_missing:
        tags.append("齐")
    if base_missing:
        tags.append("机器底图也缺")
    if not plan and not jc["line"]:
        if not base_missing:
            tags.append("只有机器底图")
    else:
        if not jc["line"]:
            tags.append("缺判断栏")
        if not plan:
            tags.append("缺计划行")
    if no_script or fallback:
        tags.append("缺持仓剧本")
    if panic:
        tags.append("带恐慌半仓")
    bits: list[str] = []
    bits.append(
        f"计划行 v{plan.get('version') or '—'}(庭日 {_day(plan.get('court_day')) or '—'})"
        if plan
        else "计划行没有(庭那一半缺)"
    )
    bits.append(
        f"线卡判断栏 {jc['line']} 条(主攻 {jc['line_attack']})· 票卡判断栏 {jc['stock']} 条"
        if jc["line"] or jc["stock"]
        else "判断栏 0 条(研判场 / 庭那一半缺 ⇒ 以盘面认线)"
    )
    bits.append(
        "机器底图 " + " · ".join(f"{k} {v}" for k, v in cards.items())
        if not base_missing
        else "机器底图一张都没有(object_card_night 缺 account:_ / market:_ / line:* / stock:*)"
    )
    if codes:
        sd = []
        for c in codes:
            if c in no_script:
                sd.append(f"{c} 剧本没有(往回 5 个交易日都找不到)")
            elif c in fallback:
                sd.append(f"{c} 剧本是 {fallback[c]:%m-%d} 的")
        bits.append(
            "持仓剧本盖住 "
            + f"{len(codes) - len(no_script) - len(fallback)}/{len(codes)} 只"
            + (" · " + " · ".join(sd) if sd else "")
        )
    if gear_src == "machine_anchor":
        bits.append(f"环境档取机器锚 {gear_label(gear)}")
    elif gear_src is None:
        bits.append("环境档读不到(计划行与机器锚都缺 ⇒ 快核按未知态拒买入)")
    if panic:
        bits.append(
            f"恐慌半仓 {len(panic)} 只("
            + "、".join(str(x.get("code")) for x in panic)
            + " · 09:25:40 答补不补另一半)"
        )
    elif panic is None:
        bits.append(f"恐慌半仓读不到({panic_why})")
    # 派工单 D(DEC-341):打法表 · 落对象 两段(缺打法表 ⇒ 标「无夜版」· 落对象漏写的点名)· 读坏只少这一段
    pb_lines = _safe_lines(lambda: playbook_lines(conn, service_date))
    cd_lines = _safe_lines(lambda: catalyst_lines(conn, service_date))
    pb_head = pb_lines[0] if pb_lines else ""
    if pb_head.startswith("📋 打法表:没有"):
        tags.append("缺打法表")
    elif "无夜版" in pb_head:
        tags.append("无夜版")
    if pb_head:
        bits.append(pb_head.replace("📋 ", ""))
    if cd_lines:
        bits.append(cd_lines[0].replace("📌 ", ""))
    return {
        "service_date": service_date,
        "has_plan": bool(plan),
        "gear": gear,
        "gear_source": gear_src,
        "gear_label": gear_label(gear) if gear else None,
        "anchor": anchor,
        "judged_lines": jc["line"],
        "attack_lines": jc["line_attack"],
        "judged_stocks": jc["stock"],
        "base_cards": cards,
        "base_missing": base_missing,
        "holdings": codes,
        "scripts": scripts,
        "no_script": no_script,
        "fallback_script": fallback,
        "panic_half": panic,
        "panic_half_why": panic_why,
        "playbook_lines": pb_lines,
        "catalyst_lines": cd_lines,
        "tags": tags,
        "text": f"🌙 夜里产物:{' · '.join(tags) or '—'} —— " + " · ".join(bits),
    }


# ════════════════════════════════════ 线卡 · 票卡 ════════════════════════════════════

#: 线卡机器栏在卡面 / 页面上先印的几格(`line_tick_5min` 收盘那一拍 · W3 夜版)
LINE_HEAD_CELLS: tuple[tuple[str, str], ...] = (
    ("line.n_sealed", "收盘封"),
    ("line.n_broken", "炸"),
    ("line.n_limit_down", "跌停"),
    ("line.line_state", "线状态"),
    ("line.leader_code", "龙头"),
    ("line.page_rank", "主线页名次"),
)


def line_cards(conn: Any, service_date: date) -> list[dict[str, Any]]:
    """服务这一天的线卡(机器栏 ⋈ 判断栏)· 一条线一行:{line_key, cells, judgement | None, attack, page_rank}.

    有判断栏没有夜版卡的线照列(cells 空 ⇒ 读方逐格印「没采到」);排序:主攻 → 有判断栏 → 主线页名次 → 线键。
    """
    cards = {
        str(r["object_key"]): dict(r.get("cells") or {})
        for r in _q(
            conn,
            "SELECT object_key, cells FROM object_card_night WHERE service_date = %s AND kind = 'line'",
            (service_date,),
        )
    }
    js = {
        str(r["object_key"]): r
        for r in _q(
            conn,
            "SELECT object_key, fields, by_task, written_at, settlement, settled_at FROM card_judgement "
            "WHERE service_date = %s AND kind = 'line'",
            (service_date,),
        )
    }
    out: list[dict[str, Any]] = []
    for k in sorted(set(cards) | set(js)):
        j = js.get(k)
        f = dict((j or {}).get("fields") or {})
        cells = cards.get(k) or {}
        pr = (cells.get("line.page_rank") or {}).get("v")
        out.append(
            {
                "line_key": k,
                "cells": cells,
                "has_card": k in cards,
                "judgement": (
                    {
                        "strong_if": f.get("strong_if") or [],
                        "weak_if": f.get("weak_if") or [],
                        "counter": f.get("counter"),
                        "roles": f.get("roles") or [],
                        "attack": bool(f.get("attack")),
                        "by_task": j.get("by_task"),
                        "written_at": j.get("written_at"),
                        "settlement": j.get("settlement"),
                    }
                    if j
                    else None
                ),
                "attack": bool(f.get("attack")),
                "page_rank": pr if isinstance(pr, int | float) else None,
            }
        )
    out.sort(
        key=lambda x: (
            not x["attack"],
            x["judgement"] is None,
            x["page_rank"] is None,
            x["page_rank"] or 0,
            x["line_key"],
        )
    )
    return out


#: 收盘那一拍的五格(`line_tick_5min` 同一个作业出 · 主线页名次不在内)—— 全部线同因缺时原因提到段头(工单 2026-11-24 第二轮 R12-b)
LINE_CLOSE_KEYS: tuple[str, ...] = tuple(k for k, _ in LINE_HEAD_CELLS if k != "line.page_rank")
#: 五格都缺时的合称(R12-b 每条线只印「收盘读数没采到」)
LINE_CLOSE_LABEL = "收盘读数"


def _miss_reason(c: Any) -> tuple[str, str] | None:
    """一格缺 ⇒ (缺失语义中文, 原因 · 可空);有值 · 或缺而陈旧(带数据日 · 各印各的)⇒ None(不参与合并)."""
    if not isinstance(c, Mapping):
        return ("没采到", "卡上没有这一格")
    if c.get("v") is not None or c.get("stale"):
        return None
    return (
        MISSING_ZH.get(str(c.get("missing") or ""), "判不出"),
        str(c.get("note") or "").strip(),
    )


def _reason_text(r: tuple[str, str]) -> str:
    """(缺失语义, 原因)→ 与 `cell_text` 同一个写法「没采到(原因)」."""
    return f"{r[0]}({r[1]})" if r[1] else r[0]


def shared_close_reason(cards: Sequence[Mapping[str, Any]]) -> tuple[str, str] | None:
    """全部(有夜版卡的)线的收盘五格里,缺的格都是**同一个原因** ⇒ 这个原因;否则 / 缺的不到 2 格 ⇒ None(R12-b).

    段头印一遍「机器栏收盘读数没采到:<原因>」,每条线只印「机器栏:收盘读数没采到 · 主线页名次 N」—— 卡 #5391
    (11-24 07:51 · 15 条线 × 五格)同一句「没采到(作业 intraday_readings_job 截至此刻没有回执 …)」重复约 75 遍。
    🔴 判的是「**每条**有夜版卡的线、收盘五格**全**缺、原因**同一个**」(复评必改 1):只要有一条线有一格有值就不出段头 ——
    段头那句写着「下面各线同此」,13 条线有值、2 条页外线缺时印它就是假话(R11 之后页外线没有线表行是常态)。
    那种情形各线照 R12-a 各印各的(缺的线一条线里原因印一遍)。少于 2 条线 ⇒ 也不出段头(没有可省的)。
    """
    seen: set[tuple[str, str]] = set()
    n_lines = 0
    for c in cards:
        if not c.get("has_card", True):
            continue
        cells = c.get("cells") or {}
        for k in LINE_CLOSE_KEYS:
            r = _miss_reason(cells.get(k))
            if r is None:
                return None
            seen.add(r)
        n_lines += 1
    return next(iter(seen)) if len(seen) == 1 and n_lines >= 2 else None


def shared_close_reason_line(r: tuple[str, str]) -> str:
    """段头那一句(R12-b · 原因只在这里印一遍)."""
    return f"机器栏收盘读数{r[0]}:{r[1]}" if r[1] else f"机器栏收盘读数{r[0]}"


def line_head_text(cells: Mapping[str, Any], *, shared: tuple[str, str] | None = None) -> str:
    """线卡机器栏一句:收盘封 N · 炸 N · 跌停 N · 线状态 · 龙头 · 主线页名次(缺的格按缺失语义写).

    同一条线里 ≥2 格因**同一个原因**缺 ⇒ 合成一句「收盘封 · 炸 · … 没采到(<原因一遍>)」(放在其中第一格的位置 · 工单第二轮 R12-a);
    有值的格照旧各印各的,原因不同的缺格各带各的原因。`shared` = 段头已印过的那个原因(`shared_close_reason` · R12-b)⇒ 同因缺的格
    只印「没采到」不再带原因,收盘五格全缺 ⇒「收盘读数没采到」。全有值 ⇒ 与原先逐字相同。
    """
    labels = dict(LINE_HEAD_CELLS)
    reasons = {key: _miss_reason(cells.get(key)) for key, _ in LINE_HEAD_CELLS}
    done: set[str] = set()
    bits: list[str] = []
    for key, lab in LINE_HEAD_CELLS:
        if key in done:
            continue
        c = cells.get(key)
        r = reasons[key]
        if r is None:
            if key == "line.line_state" and isinstance(c, Mapping) and c.get("v") is not None:
                bits.append(f"{lab} {LINE_STATE_ZH.get(str(c['v']), str(c['v']))}")
            else:
                bits.append(f"{lab} {cell_text(c)}")
            continue
        group = [k for k, _ in LINE_HEAD_CELLS if k not in done and reasons[k] == r]
        done.update(group)
        if shared is not None and r == shared:
            if set(LINE_CLOSE_KEYS) <= set(group):
                rest = [k for k in group if k not in LINE_CLOSE_KEYS]
                bits.append(f"{LINE_CLOSE_LABEL}{r[0]}")
                if rest:
                    bits.append(f"{' · '.join(labels[k] for k in rest)} {r[0]}")
            else:
                bits.append(f"{' · '.join(labels[k] for k in group)} {r[0]}")
            continue
        if len(group) >= 2:
            bits.append(f"{' · '.join(labels[k] for k in group)} {_reason_text(r)}")
        else:
            bits.append(f"{lab} {cell_text(c)}")
    return " · ".join(bits)


def line_judgement_text(j: Mapping[str, Any] | None) -> str:
    """线卡判断栏一句:强:… ∣ 坏:… · 反方:… · 角色:…(没有判断栏 ⇒「机器底图 · 夜里没判」).

    给用户的两张卡(研判场线卡首屏 · 晨间底图)都经这里 ⇒ 条件句走 `cond_human`(读数字典人话名 · 键不上卡 · F8);
    终稿网页的线卡(`final_pages_kinds`)同样走 `conds_human`。
    """
    if not j:
        return NO_JUDGEMENT_TEXT
    roles = " / ".join(
        f"{r.get('code')} {ROLE_ZH.get(str(r.get('role') or ''), r.get('role') or '?')}"
        for r in j.get("roles") or []
        if isinstance(r, Mapping)
    )
    return (
        f"怎样算强:{conds_human(j.get('strong_if'))} · 怎样算坏:{conds_human(j.get('weak_if'))}"
        + (f" · 最强反方:{j['counter']}" if j.get("counter") else "")
        + (f" · 角色:{roles}" if roles else "")
    )


# ════════════════════════════════════ 打法表 · 落对象(派工单 D · DEC-341)════════════════════════════════════

#: 三本账开不开 → 中文
BOOK_OPEN_ZH: dict[str, str] = {"on": "开", "half": "半开", "off": "关"}
BOOK_ZH: dict[str, str] = {"trend": "顺势", "contra": "逆向", "event": "事件"}
DISPOSAL_ZH: dict[str, str] = {
    "pool": "进候选池",
    "watch": "点名盯盘",
    "map": "映射",
    "skip": "不做",
}


def _safe_lines(fn: Any) -> list[str]:
    try:
        return list(fn())
    except Exception as e:  # noqa: BLE001 · 读坏只少这一段(写明读失败 · 不画成「没有」)
        return [f"⚠️ 读失败({type(e).__name__})· 这一段没出成,不是没有"]


def playbook_lines(conn: Any, service_date: date) -> list[str]:
    """晨间底图卡的打法表一段(规则 playbook.table):三本账开 / 半开 / 关 · 偏好的买法与买在哪一刻 · 路径预案主情形 · 三本账候选池各几个对象 ·
    与前一天逐字相同几行 · 没有 ⇒ 一行「没有(无夜版)」。"""
    from src.db.playbook import MOMENTS, current

    cur = current(conn, service_date)
    if cur is None:
        return [f"📋 打法表:没有({service_date} 夜链没写 ⇒ 执行官开场写简版 · 标「无夜版」)"]
    b = cur.get("body") or {}
    books = b.get("books") or {}
    opens = " · ".join(
        f"{BOOK_ZH[k]}{BOOK_OPEN_ZH.get(str((books.get(k) or {}).get('open')), '?')}"
        for k in ("trend", "contra", "event")
    )
    prefer = "、".join(
        str(x.get("entry_class")) for x in (b.get("prefer_entries") or []) if isinstance(x, Mapping)
    )
    mo = str((b.get("when_to_buy") or {}).get("moment") or "")
    paths = b.get("paths") or []
    main = paths[0] if paths and isinstance(paths[0], Mapping) else {}
    pools = b.get("pools") or {}
    pool_n = " · ".join(
        f"{BOOK_ZH[k]} {len(pools.get(k) or [])}" for k in ("trend", "contra", "event")
    )
    tag = (
        "无夜版 · 执行官自写简版"
        if cur.get("no_night_version")
        else f"写方 {cur.get('written_by')}"
    )
    head = f"📋 打法表 v{cur['version']}({tag}):{opens} · 偏好 {prefer or '—'} · 买在{MOMENTS.get(mo, mo or '—')}"
    out = [head]
    if main:
        ci = main.get("confirm_if") or {}
        out.append(
            f"　路径预案主情形「{main.get('name')}」:{ci.get('obj') or ''} {ci.get('metric')} {OP_ZH.get(str(ci.get('op')), ci.get('op'))} "
            f"{ci.get('value')} @{ci.get('by')} 前 ⇒ {main.get('action') or main.get('buy_when') or main.get('holdings_do') or ''}"
            + (f"(另 {len(paths) - 1} 个备选)" if len(paths) > 1 else "")
        )
    out.append(f"　三本账候选池:{pool_n}")
    same = cur.get("rows_same_as_prev") or []
    if same:
        out.append(f"　与前一天逐字相同 {len(same)} 行:{'、'.join(same[:8])}")
    if b.get("market_line"):
        out.append(f"　市场一句话:{str(b['market_line'])[:80]}")
    return out


def catalyst_lines(conn: Any, service_date: date) -> list[str]:
    """晨间底图卡【落对象】一段(规则 sentinel.catalyst_disposal):每条隔夜事实四选一 · 正负面机器标 ‖ 哨兵裁 · 漏写的逐条点名(载体不静默).

    读 `fact_rows`(隔夜事实清单 ⋈ 落对象 · 包 D 读口)· 第一行是计数(`night_form` 摘进形态那一句)· 晚到的(落对象之后才进清单)另标不冤枉。"""
    from src.feishu.dash_cards import (
        FACT_SOURCE_ZH,
        FRESH_ZH,
        LEVEL_ZH,
        MONEY_VERDICT_ZH,
        POLARITY_ZH,
        obj_label,
    )

    fr = fact_rows(conn, service_date)
    rows = fr.get("rows") or []
    extra = fr.get("extra") or []
    disposed = [r["disposal"] for r in rows if r.get("disposal")] + list(extra)
    if not rows and not extra:
        # 卡面不写「清单」二字(DEC-338 退役的夜里名单说法 · test_w7b_morning_base_map_pg RETIRED_WORDS 钉)
        return ["📌 落对象:隔夜事实 0 条 · 落对象 0 条"]
    cnt: dict[str, int] = {}
    for x in disposed:
        cnt[str(x.get("disposal"))] = cnt.get(str(x.get("disposal")), 0) + 1
    miss = [r for r in rows if r.get("missing")]
    late = [r for r in rows if r.get("late")]
    head = (
        f"📌 落对象:隔夜事实 {fr.get('n_list', len(rows))} 条 · 已落 {len(disposed)} 条("
        + (" · ".join(f"{DISPOSAL_ZH.get(k, k)} {v}" for k, v in cnt.items()) or "—")
        + ")"
        + (f" · 🔴 漏 {len(miss)} 条:{'、'.join(str(m['fact_ref']) for m in miss)}" if miss else "")
        + (f" · 晚到 {len(late)} 条(落对象之后才进清单 · 不算漏)" if late else "")
    )
    out = [head]

    def _one(ref: Any, x: Mapping[str, Any], f: Mapping[str, Any] | None) -> str:
        tgt = (x.get("target") or {}).get("key") or "、".join(x.get("codes") or []) or "—"
        money = (x.get("confirmed_by_money") or {}).get("verdict")
        hint = (f or {}).get("polarity_hint")
        pol = (
            f"正负面 机器标 {POLARITY_ZH.get(str(hint), str(hint)) if hint else '—'} ‖ 哨兵裁 "
            f"{POLARITY_ZH.get(str(x.get('polarity')), str(x.get('polarity') or '—'))}"
        )
        from src.core.newsys_words import prior_ruling_text

        prt = prior_ruling_text(x)
        if prt:
            pol += f"({prt})"
        plog = x.get("polarity_log")
        last = plog[-1] if isinstance(plog, list) and plog else None
        if isinstance(last, Mapping):
            pol += f"(盘中 {last.get('by') or '?'} 改成 {POLARITY_ZH.get(str(last.get('to')), last.get('to'))})"
        src = FACT_SOURCE_ZH.get(str((f or {}).get("source") or x.get("source") or ""), "")
        title = str(x.get("title") or (f or {}).get("title") or x.get("why") or "")[:60]
        return (
            f"　{ref} → {DISPOSAL_ZH.get(str(x['disposal']), x['disposal'])}"
            + (f" {BOOK_ZH.get(str(x.get('book')), '')}账" if x.get("book") else "")
            + (f" {obj_label(tgt)}" if tgt != "—" else "")
            + f"({LEVEL_ZH.get(str(x.get('level')), x.get('level'))} · "
            + f"{FRESH_ZH.get(str(x.get('freshness')), x.get('freshness'))} · {pol}"
            + (f" · {MONEY_VERDICT_ZH.get(str(money), money)}" if money else "")
            + (f" · {src}" if src else "")
            + f"):{title}"
            + (f" · 不做:{str(x.get('why') or '')[:40]}" if x.get("disposal") == "skip" else "")
        )

    for r in rows:
        x = r.get("disposal")
        if x:
            out.append(_one(r["fact_ref"], x, r))
        elif r.get("missing"):
            out.append(f"　🔴 漏:{r['fact_ref']} {str(r.get('title') or '')[:60]}(哨兵没落对象)")
    for x in extra:
        out.append(_one(x.get("fact_ref"), x, None) + " · 哨兵另加(隔夜事实表里没有)")
    return out


def legacy_expect(script: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """旧剧本只写了竞价三档(`auction{exceed, meet, miss}`)⇒ 折成次日预期表三支 `{beat, inline, miss}`(纯函数 · 读法兼容 ·
    每支按「⇒」拆 if / do · 没有箭头整句既是条件也是动作 · 与 `expect_settlement.fold_auction` 同一个拆法)· 没有 ⇒ None."""
    auc = (script or {}).get("auction")
    if not isinstance(auc, Mapping):
        return None
    out: dict[str, Any] = {}
    for old, new in (("exceed", "beat"), ("meet", "inline"), ("miss", "miss")):
        t = str(auc.get(old) or "").strip()
        if not t:
            continue
        for arrow in ("⇒", "=>", "→", "->"):
            if arrow in t:
                a, b = t.split(arrow, 1)
                out[new] = {"if": a.strip(), "do": b.strip()}
                break
        else:
            out[new] = {"if": t, "do": t}
    return out or None


def close_as_of(conn: Any, service_date: date) -> datetime | None:
    """服务日的前一交易日 15:00(北京 · 夜里看「两张榜」取的那一拍截点)· 日历判不出 ⇒ None."""
    from src.core.time_utils import _CN_TZ  # noqa: PLC2701
    from src.fetch.line_facts import prev_trading_day

    d = prev_trading_day(conn, service_date)
    return datetime(d.year, d.month, d.day, 15, 0, tzinfo=_CN_TZ) if d else None


def board_object_rows(conn: Any, as_of: datetime) -> dict[str, Any]:
    """两张榜上的对象 + 状态两栏(`boards_view` ⋈ `object_state_pairs`)⇒ `{tick_ts, rows: [{board, rank_强度, rank_容量, …榜行, pair}], blocked, why}`.

    同一个对象两张榜都上 ⇒ 一行(`board` = 强度 / 容量 / 两张都上);被拦的另列(不占名额);一拍都没有 ⇒ rows=[] + why。"""
    bv = boards_view(conn, as_of)
    s, c = bv.get("strength") or {}, bv.get("capacity") or {}
    merged: dict[str, dict[str, Any]] = {}
    for tag, b in (("强度", s), ("容量", c)):
        for r in b.get("rows") or []:
            k = str(r.get("object_key"))
            if k in merged:
                merged[k]["board"] = "两张都上"
                merged[k][f"rank_{tag}"] = r.get("rank")
            else:
                merged[k] = {**r, "board": tag, f"rank_{tag}": r.get("rank")}
    blocked: dict[str, dict[str, Any]] = {}
    for b in (s, c):
        for r in b.get("blocked") or []:
            blocked.setdefault(str(r.get("object_key")), dict(r))
    with conn.transaction():
        pairs = object_state_pairs(conn, [*merged, *blocked], as_of)
    for k, r in merged.items():
        r["pair"] = pairs.get(k)
    for k, r in blocked.items():
        r["pair"] = pairs.get(k)
    return {
        "tick_ts": s.get("tick_ts") or c.get("tick_ts"),
        "rows": list(merged.values()),
        "blocked": list(blocked.values()),
        "why": s.get("why") or c.get("why"),
    }


def board_object_lines(bo: Mapping[str, Any] | None) -> list[str]:
    """晨间底图卡「两张榜上的对象」一段(纯函数 · 簇 / 板块 / 没入簇的原因词线 · 状态 机器初判 ‖ 模型裁定 · 被拦的另列)."""
    from src.feishu.dash_cards import obj_label, state_pair_text

    if not bo:
        return ["── 两张榜上的对象:读不到 ──"]
    rows = bo.get("rows") or []
    tick: Any = bo.get("tick_ts")
    tick_s = (
        tick.strftime("%m-%d %H:%M")
        if isinstance(tick, datetime)
        else (str(tick)[5:16] if tick else "—")
    )
    if not rows and not bo.get("blocked"):
        return [f"── 两张榜上的对象:那一拍没有({bo.get('why') or '线表没有常规拍'})──"]
    out = [f"── 两张榜上的对象 {len(rows)} 个(线表 {tick_s} 那一拍 · 簇 / 板块 / 没入簇的线)──"]
    for r in rows:
        ranks = " · ".join(
            f"{t}榜第 {r[f'rank_{t}']}" for t in ("强度", "容量") if r.get(f"rank_{t}") is not None
        )
        sealed = r.get("sealed_share")
        med = r.get("member_pct_median")
        bits = [
            f"封板占比 {float(sealed):.0f}%" if sealed is not None else "",
            f"成员涨幅中位 {float(med):+.2f}%" if med is not None else "",
            f"成员 {r['n_members']} 只" if r.get("n_members") is not None else "",
        ]
        out.append(
            f"🏷 {obj_label(r.get('object_key'), r.get('name'))} · {ranks}"
            + (" · " + " · ".join(b for b in bits if b) if any(bits) else "")
            + f" · {state_pair_text(r.get('pair'))}"
        )
    for r in bo.get("blocked") or []:
        out.append(
            f"⛔ 被拦:{obj_label(r.get('object_key'), r.get('name'))} · {r.get('blocked_why') or '状态派发确认'}"
            f" · {state_pair_text(r.get('pair'))}"
        )
    return out


# ════════════════════════════════════ 新系统展示面读层(WO-F · 2026-11-27)════════════════════════════════════
#
# 夜里三张看板 · 晨间底图卡 · 作战台网页 / 面板共用的读法:只调上游包给的读口(打法表 `playbook` · 簇 `theme_cluster` ·
# 两张榜 `line_facts` · 对象状态 `desk_floors.object_state` · 两种止损腿 `trigger_ledger` · 次日预期表 `expect_settlement` ·
# 落对象 `catalyst_disposals` · 被拦留痕 `desk_rejections` · 恐慌仓 `desk_jobs.panic_half_positions`)· 只在没有读口时写只读 SQL
# (列出处写在函数说明里)· 失败照抛给调用方(看板各自 `_guarded` 兜底印「读取失败」· 不画成 0 条)。


def names_of(conn: Any, codes: Iterable[str]) -> dict[str, str]:
    """票码 → 名(`stocks.name` · 铁律 12 名从库里核)· 读不到的码不出键."""
    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return {}
    return {
        str(r["code"]): str(r["name"])
        for r in _q(conn, "SELECT code, name FROM stocks WHERE code = ANY(%s)", (cs,))
        if r.get("name")
    }


def playbook_body_of(conn: Any, plan_date: date) -> dict[str, Any] | None:
    """某一天打法表当前版的整张表(`playbook.current(...).body`)· 没有 ⇒ None."""
    from src.db.playbook import current

    cur = current(conn, plan_date)
    return dict(cur.get("body") or {}) if cur else None


def playbook_revisions(
    conn: Any, plan_date: date, *, writers: Iterable[str] | None = None
) -> list[dict[str, Any]]:
    """这一天打法表每一版改了哪几行(改前 → 改后 · 引的读数)· `writers` 给了只要这些写方的版(如哨兵 `overnight_sentinel`).

    只读 SQL(`playbook_versions` · 包 D 迁移 0348 · 没有读口给 `changes` / `cited` 两列)· 改前 = 上一版那一行(第一版没有上一版 ⇒「—」)。
    ⇒ `[{version, kind, written_by, written_at, note, rows: [{row_id, label, before, after, reading}], cited}]`。
    """
    from src.feishu.dash_cards import playbook_rows

    vs = _q(
        conn,
        "SELECT version, kind, written_by, written_at, body, changed_rows, changes, cited, note "
        "FROM playbook_versions WHERE plan_date = %s ORDER BY version",
        (plan_date,),
    )
    want = {str(w) for w in writers} if writers is not None else None
    out: list[dict[str, Any]] = []
    prev_rows: dict[str, dict[str, Any]] = {}
    for v in vs:
        rows_now = {r["row_id"]: r for r in playbook_rows(v.get("body") or {})}
        if want is None or str(v.get("written_by")) in want:
            chg = []
            reads = {
                str(c.get("path") or ""): c.get("reading")
                for c in (v.get("changes") or [])
                if isinstance(c, Mapping)
            }
            for rid in v.get("changed_rows") or []:
                a, b = prev_rows.get(rid), rows_now.get(rid)
                chg.append(
                    {
                        "row_id": rid,
                        "label": (b or a or {}).get("label") or rid,
                        "before": (a or {}).get("text"),
                        "after": (b or {}).get("text"),
                        "reading": reads.get(rid) or (b or {}).get("reading"),
                    }
                )
            out.append(
                {
                    "version": v.get("version"),
                    "kind": v.get("kind"),
                    "written_by": v.get("written_by"),
                    "written_at": v.get("written_at"),
                    "note": v.get("note"),
                    "rows": chg,
                    "cited": list(v.get("cited") or []),
                }
            )
        prev_rows = rows_now
    return out


def cluster_view(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """簇:机器提议(三样依据 · `theme_cluster_proposal_daily` 当天)与认定(`theme_cluster` 截至 as_of 有效的 · 核心池逐只)并排.

    认定那一边走读口 `theme_cluster.valid_clusters` / `desk_panel.lines.pool_asof`(机器行读版本库 `machine_pool_asof` · 含已删的池成员 · 标删);提议表与「不认」留痕(`theme_cluster_ruling_log`
    op='reject')没有读口 ⇒ 只读 SQL。⇒ `{proposals: [...], clusters: [{…, pool: [...]}], rejected: [...], names: {码: 名}}`。
    """
    from src.db import theme_cluster as tc
    from src.desk_panel.lines import pool_asof

    proposals = _q(
        conn,
        "SELECT trade_date, proposal_code, name, member_lines, n_codes, cooccur, overlap, corr20, pairs, thresholds, built_at "
        "FROM theme_cluster_proposal_daily WHERE trade_date = %s ORDER BY proposal_code",
        (trade_date,),
    )
    clusters = []
    codes: set[str] = set()
    for c in tc.valid_clusters(conn, as_of):
        # 🔴 12-03 路 C 回执 C-3:截点回放的机器池读版本库(现行表机器行先删后插 ⇒ 过去截点的那批已经没了)
        pool = pool_asof(conn, c["cluster_code"], as_of, include_removed=True)
        codes.update(str(p["code"]) for p in pool)
        clusters.append({**c, "pool": pool})
    rejected = _q(
        conn,
        "SELECT service_date, task_id, op, cluster_code, payload, evidence, result, created_at FROM theme_cluster_ruling_log "
        "WHERE op = 'reject' AND created_at <= %s AND service_date >= %s ORDER BY created_at",
        (as_of, trade_date),
    )
    return {
        "proposals": proposals,
        "clusters": clusters,
        "rejected": rejected,
        "names": names_of(conn, codes),
    }


def boards_view(conn: Any, as_of: datetime, n: int | None = None) -> dict[str, Any]:
    """两张榜(`line_facts.strength_board` / `capacity_board` · 对象 = 有效簇 ∪ 板块 ∪ 没入簇的原因词线 · 被拦的另列)."""
    from src.fetch.line_facts import BOARD_TOP_N, capacity_board, strength_board

    k = int(n or BOARD_TOP_N)
    return {"strength": strength_board(conn, as_of, k), "capacity": capacity_board(conn, as_of, k)}


def object_state_pairs(
    conn: Any, keys: Iterable[str], as_of: datetime
) -> dict[str, dict[str, Any]]:
    """一批对象的状态两栏(机器初判 ‖ 模型裁定)⇒ {对象键: `desk_floors.object_state` 原样 + `machine_at` · `machine_basis` · `machine_n` ·
    `evidence_n`}(`dash_cards.state_pair_*` 的入参)· 某个对象读坏 ⇒ 那个对象 `state='unknown'` + notes(不毁整批).

    机器那一栏的「那一拍 · 依据几条」取线表 `line_tick_5min` 截至 as_of 最近一拍的 `machine_basis.classes`(包 B1 列 · 没有读口 ⇒ 只读 SQL);
    模型那一栏的依据条数取 `line_state_ruling.effective_rulings(...).evidence`。
    """
    from src.db.desk_floors import object_state
    from src.db.line_state_ruling import effective_rulings

    ks = sorted({str(k) for k in keys if k and ":" in str(k)})
    if not ks:
        return {}
    from src.core.time_utils import _CN_TZ  # noqa: PLC2701

    t = as_of.replace(tzinfo=_CN_TZ) if as_of.tzinfo is None else as_of.astimezone(_CN_TZ)
    ticks = {
        str(r["line_key"]): r
        for r in _q(
            conn,
            "SELECT DISTINCT ON (line_key) line_key, tick_ts, machine_state, machine_basis FROM line_tick_5min "
            "WHERE trade_date = %s AND tick_ts <= %s AND line_key = ANY(%s) ORDER BY line_key, tick_ts DESC",
            (t.date(), t, ks),
        )
    }
    with conn.transaction():
        rul = effective_rulings(conn, ks, as_of)
    out: dict[str, dict[str, Any]] = {}
    for k in ks:
        st = dict(object_state(conn, k, as_of))
        tk: Mapping[str, Any] = ticks.get(k) or {}
        mb = tk.get("machine_basis") if isinstance(tk.get("machine_basis"), Mapping) else None
        st["machine_at"] = tk.get("tick_ts")
        st["machine_basis"] = mb
        cls = (mb or {}).get("classes")
        st["machine_n"] = len(cls) if isinstance(cls, list) else None
        ev = (rul.get(k) or {}).get("evidence")
        st["evidence_n"] = len(ev) if isinstance(ev, list) else None
        out[k] = st
    return out


#: 两种止损腿认的腿名(`object_cards._STRUCTURE_LEGS` / `_DISASTER_LEG` 同一组)
STRUCTURE_LEGS: tuple[str, ...] = ("conditional_exit", "intraday_stop")
DISASTER_LEG = "disaster_stop"


def holding_exits(
    conn: Any, codes: Iterable[str], *, today: date, expect_day: date | None = None
) -> dict[str, dict[str, Any]]:
    """每只持仓此刻挂着的两种止损 + 复核点 + 次日预期表三支(纯读)⇒ {码: {structure, disaster, review, expect, compiled, expect_source}}.

    - 两种止损 / 复核点:`trigger_ledger` 活腿(`status='armed'` · 卖出侧 · 含生效日晚于今天的 ⇒ 卡上标「次一交易日才生效」)——
      只读 SQL,取法与账户卡 `object_cards._sell_legs` 同(结构止损 = `conditional_exit` / `intraday_stop` 最紧那条 · 口径
      `mechanical_checks.stop_basis` · 灾难止损 = `disaster_stop`〔宽度来历 `exit_structure.binding`〕· 复核点 = 卖出 above 腿
      `exit_structure.realize_target`,没有 ⇒ 触发价);
    - 次日预期表:`expect_settlement.expects_for(conn, expect_day, codes)`(剧本优先 · 没有 ⇒ 成交钩子存的第一版)。
    """
    from src.db.expect_settlement import expects_for

    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return {}
    rows = _q(
        conn,
        "SELECT code, leg, trigger_type, value, stop_price, effective_from, mechanical_checks FROM trigger_ledger "
        "WHERE code = ANY(%s) AND arm_side = 'sell' AND status = 'armed' AND trigger_type IN ('below', 'above')",
        (cs,),
    )
    out: dict[str, dict[str, Any]] = {
        c: {"structure": None, "disaster": None, "review": None} for c in cs
    }
    for r in rows:
        o = out[str(r["code"])]
        _mc = r.get("mechanical_checks")
        mc: Mapping[str, Any] = _mc if isinstance(_mc, Mapping) else {}
        _es = mc.get("exit_structure")
        es: Mapping[str, Any] = _es if isinstance(_es, Mapping) else {}
        try:
            v = float(r["value"]) if r.get("value") is not None else None
        except (TypeError, ValueError):
            v = None
        if v is None:
            continue
        leg = str(r.get("leg") or "")
        if r["trigger_type"] == "below":
            if leg in STRUCTURE_LEGS and v >= float((o["structure"] or {}).get("px", -1.0)):
                o["structure"] = {
                    "px": v,
                    "basis": mc.get("stop_basis"),
                    "effective_from": r.get("effective_from"),
                }
            elif leg == DISASTER_LEG and v >= float((o["disaster"] or {}).get("px", -1.0)):
                o["disaster"] = {
                    "px": v,
                    "effective_from": r.get("effective_from"),
                    "binding": es.get("binding"),
                    "below_structure_pct": es.get("below_structure_pct"),
                }
        else:
            try:
                rv = float(es["realize_target"]) if es.get("realize_target") else v
            except (TypeError, ValueError):
                rv = v
            if o["review"] is None or rv < float(o["review"]):
                o["review"] = rv
                o["review_effective_from"] = r.get("effective_from")
    exp = expects_for(conn, expect_day or today, cs)
    for c in cs:
        e = exp.get(c) or {}
        out[c]["expect"] = e.get("expect")
        out[c]["compiled"] = e.get("compiled")
        out[c]["expect_source"] = e.get("source")
    return out


def account_night_cells(conn: Any, service_date: date) -> dict[str, Any]:
    """服务这一天的夜版账户卡格子(`object_card_night` kind=account · W3 夜版 · 包 C 新格:两种止损 · 组合热度)· 没有 ⇒ {}."""
    rows = _q(
        conn,
        "SELECT cells FROM object_card_night WHERE service_date = %s AND kind = 'account' ORDER BY object_key LIMIT 1",
        (service_date,),
    )
    return dict((rows[0] if rows else {}).get("cells") or {})


_SQL_CAP_POSITIONS = (
    "SELECT code, quantity_shares::float8 AS shares, current_price::float8 AS price, cost_price::float8 AS cost "
    "FROM holdings WHERE account_id = 'main' AND closed_at IS NULL AND COALESCE(direction, 'long') = 'long' "
    "AND quantity_shares > 0 AND code = ANY(%s)"
)


def cap_positions(conn: Any, codes: Iterable[str]) -> list[dict[str, Any]]:
    """只数上限要的持仓市值(展示口径 · 持仓表现价 × 股数 · 现价缺 ⇒ 按成本 · `price_basis` 如实标)."""
    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return []
    out: list[dict[str, Any]] = []
    for r in _q(conn, _SQL_CAP_POSITIONS, (cs,)):
        sh, px, cost = r.get("shares"), r.get("price"), r.get("cost")
        out.append(
            {
                "code": str(r["code"]),
                "market_value": (sh * px) if (sh and px) else None,
                "cost_value": (sh * cost) if (sh and cost) else None,
                "price_basis": "holding_table" if px else "cost",
            }
        )
    return out


def holdings_cap(
    conn: Any,
    d: date,
    codes: Iterable[str],
    equity: Any,
    gear_cap_pct: Any,
    *,
    positions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """持仓只数上限(展示读方 · 与快核同一个纯函数 `position_sizing.max_holdings_actual`:ceil(档位上限 ÷ 全部持仓的**实际**
    平均仓位)夹 4 ~ 10 · 规则 `sizing.holdings_count_dynamic` · 12-03 B-6)· `positions` 没给 ⇒ 按持仓表现价现读;
    空仓 ⇒ 平均仓位取单只上限的权益那一半(展示没有「本单」· 快核回执是权威);有持仓市值与成本都读不到 ⇒ 这一格「读不到 ·
    记缺」(`cap_missing` · `n=None` · 不拿 0 充数也不标「按成本算」· 评审 12-04 S-6)。`d` 只为签名稳定(旧口径按 `d` 读成交额)."""
    from src.analytics.position_sizing import max_holdings_actual, single_cap_pct

    _ = d
    eq = float(equity) if equity not in (None, "") else None
    cap = float(gear_cap_pct) if gear_cap_pct not in (None, "") else None
    from src.desk_panel.lines import cap_missing, unreadable_positions

    pos = positions if positions is not None else cap_positions(conn, codes)
    missing = unreadable_positions(pos)
    if missing:
        return cap_missing(missing, cap)
    return max_holdings_actual(
        cap, equity=eq, positions=pos, empty_single_pct=float(single_cap_pct(eq, None)["pct"])
    )


def panic_positions(conn: Any, d: date) -> list[dict[str, Any]]:
    """`d` 的前一交易日按恐慌格尾盘买了一半、`d` 还持有的宽基(包 B2 读函数 `desk_jobs.panic_half_positions` 原样)·
    `d` 那天 09:25:40 竞价出来后叫醒执行官答补不补(`panic_topup`)· 第 3 个交易日 14:30 的复核点由 `desk_jobs.write_panic_review_points` 落(12-03 B-9)."""
    from src.fetch.desk_jobs import panic_half_positions

    return panic_half_positions(conn, d)


#: 恐慌半仓两句说法只住 `src/core/newsys_words.py`(一个家 · 面板也从那里取)
from src.core.newsys_words import NO_PANIC_HALF_TEXT, PANIC_POSITION_NOTE  # noqa: E402


def panic_half_of(cells: Mapping[str, Any]) -> tuple[list[dict[str, Any]] | None, str | None]:
    """账户卡 `account.panic_half` 一格 ⇒ (列表, None) · 读失败 / 卡上没有这一格 ⇒ (None, 原因)(空列表 = 没有恐慌半仓 · 不是缺)."""
    c = cells.get("account.panic_half")
    if not isinstance(c, Mapping):
        return None, "账户卡没有恐慌半仓这一格"
    v = c.get("v")
    if isinstance(v, list):
        return [dict(x) for x in v if isinstance(x, Mapping)], None
    return None, cell_text(c)


def rejections_view(conn: Any, d: date) -> dict[str, list[dict[str, Any]]]:
    """当天被拦留痕(包 A `desk_rejections.rejections_of` · 快核拒 ∪ 写口闸拒)按来源分两栏 ⇒ {quick_check: [...], write_gate: [...]}."""
    from src.db.desk_rejections import rejections_of

    rows = rejections_of(conn, d)
    return {
        "quick_check": [r for r in rows if r.get("source") == "quick_check"],
        "write_gate": [r for r in rows if r.get("source") == "write_gate"],
    }


def fact_rows(conn: Any, d: date) -> dict[str, Any]:
    """隔夜事实清单逐条 ⋈ 哨兵落对象(包 D `catalyst_disposals.fact_list` / `disposals_block`)· 一条事实一行:
    `{fact_ref, source, code, title, event_at, polarity_hint, hint_basis, disposal | None, missing, late}` · 漏的(清单里有、落对象没有)
    `missing=True`(哨兵落对象之后才进清单的 `late=True` · 不冤枉)· 另回 `extra`(哨兵另加 · 隔夜事实表里没有的落对象)与 `n_list` / `n_disposed`。"""
    from src.db.catalyst_disposals import disposals_block, fact_list

    blk = disposals_block(conn, d)
    by_ref = {str(x["fact_ref"]): x for x in blk.get("items") or []}
    miss = {str(m["fact_ref"]) for m in blk.get("missing_refs") or []}
    late = {str(m["fact_ref"]) for m in blk.get("late_refs") or []}
    rows = []
    seen: set[str] = set()
    for f in fact_list(conn, d):
        ref = str(f.get("fact_ref") or "")
        seen.add(ref)
        rows.append(
            {
                "fact_ref": ref,
                "source": f.get("source"),
                "code": f.get("code"),
                "title": f.get("title"),
                "summary": f.get("summary"),
                "event_at": f.get("event_at"),
                "polarity_hint": f.get("polarity_hint"),
                "hint_basis": f.get("hint_basis"),
                "disposal": by_ref.get(ref),
                "missing": ref in miss,
                "late": ref in late,
            }
        )
    extra = [x for r, x in by_ref.items() if r not in seen]
    return {
        "rows": rows,
        "extra": extra,
        "n_list": blk.get("n_list", len(rows)),
        "n_disposed": blk.get("n_disposed", len(by_ref)),
        "n_missing": len(miss),
        "n_late": len(late),
    }


__all__ = [
    "DISASTER_LEG",
    "board_object_lines",
    "board_object_rows",
    "close_as_of",
    "legacy_expect",
    "NO_PANIC_HALF_TEXT",
    "PANIC_POSITION_NOTE",
    "panic_half_of",
    "STRUCTURE_LEGS",
    "account_night_cells",
    "boards_view",
    "cluster_view",
    "fact_rows",
    "holding_exits",
    "holdings_cap",
    "names_of",
    "object_state_pairs",
    "panic_positions",
    "playbook_body_of",
    "playbook_revisions",
    "rejections_view",
    "BOOK_OPEN_ZH",
    "BOOK_ZH",
    "DISPOSAL_ZH",
    "catalyst_lines",
    "playbook_lines",
    "JUDGEMENT_MISSING_TEXT",
    "LINE_HEAD_CELLS",
    "LINE_STATE_ZH",
    "MISSING_ZH",
    "NO_JUDGEMENT_TEXT",
    "OP_ZH",
    "ROLE_ZH",
    "base_map_cards",
    "cell_text",
    "cond_human",
    "cond_text",
    "conds_human",
    "held_codes",
    "judgement_counts",
    "line_cards",
    "line_head_text",
    "shared_close_reason",
    "shared_close_reason_line",
    "line_judgement_text",
    "night_form",
]
