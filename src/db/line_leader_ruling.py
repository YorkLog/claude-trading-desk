"""线龙头裁定登记账 `line_leader_ruling`(DEC-311 · 2026-10-28 · 迁移 0317)

## 它治的病

🔴 **DEC-312(同日傍晚)起裁定只作读数与环节点名,不进闸**(派发 / 待分流看这条线自己的状态 · `src/fetch/line_state.py`);
以下是 DEC-311 立它时的病由(留着:它说明「龙头是谁」本身就是判断,机器选不对)。
R3「龙头断板当天待分流 · 不新买」判断板用的龙头,此前只由机器按「板高 → 首封 → 封单」选(`market_mainline_daily.leader_of`)。
10-28 机器人线:机器选 603528(一字 4 板),研判场 10-27 夜终稿写的是「钱从高位一字板 603028 / 603528 迁向换手板 000678」——
判断层看对了,机器字段改不了 ⇒ 603528 一断,整条线(连研判场说钱流入的减速器 / 轴承环)被冻约 1 小时。
**龙头 = 市场把哪只当这条线的风向标,是判断** ⇒ 研判场裁,机器只核(DEC-311 ①)。

## 边界

- **只在夜里裁**(研判场 · 对话):盘中底线的输入不许临时改(DEC-283 K3)⇒ 作战台不能裁 · 08:30 ~ 15:00 一律拒(作战台在场 + 交易时段)。
- 裁的是数据日(最新主线页日)那条线的龙头;线只能从那一页里选(与归属裁定同一个 `resolve_line`)。
- **读数不失真**:裁定龙头必须是那天**归这条线的真涨停票**,且板数在线内最高一档(≥ 最高板 − 1 · 第一天的线最高 1 板 ⇒ 首板票就能裁)——
  龙头是线内高度的读数(DEC-312 起不进闸),裁一只弱票读数就失真。机器选的那只照样留痕(`machine_leader_code`)。
- 可选 `segments` = 研判场点名的主导环节 [{name, codes[]}](环节里的票必须归这条线)⇒ 庭交作战计划时机器核梯队覆盖(DEC-311 ③)。
  🔴 **点名了环节就要调本写口**(风向标就是机器龙头时 `leader_code` 填机器龙头)—— 环节只随本写口落库;
  10-28 夜 spec 写的旧句「机器龙头就是风向标 ⇒ 不调写口」(已撤),环节点名差点只留在席位文件里、庭的覆盖核无物可核(主会话自己补调)。
- 幂等键 `(trade_date, cluster_key, source_task)`:再裁 = 覆盖。

## 冒头席与线判断(整链 1.5 / 1.6 · DEC-331 · 2026-11-09)

- `seat_kind='emergent'`(冒头席 · 线还没成线):放宽「页上有涨停」—— 线可以不在主线页上(用 `cluster_key='reason:<词>'`),
  但必须在当天 `emergent_candidates_daily` 里;龙头填候选成员里的一只(归属涨停 ∪ 大涨不封),不核板数档(还没成线 · 没有高度)。
  🔴 冒头席不进主攻(主攻仍只认主线页的行 · 新线白天由机器认线叫醒〔`line_rise` / `line_formed` / `line_spread`〕、执行官当场判;
  MCP 写口 `record_line_leader` 已拒 `seat_kind='emergent'`,本模块核心函数照收只为旧行与读方)。
- `line_view ∈ {延续, 分化, 转弱}` + `line_view_falsifier = {metric ∈ n_up / rank / max_board, op ∈ < <= > >=, value, text}`
  —— 研判场在线席「明日先手位」写的线判断,次日 20:04 `market_state` 作业按次日主线页**字面**求值结算(`line_view_settle`)。
  🔴 不用「分歧 / 退潮 / 待分流」字样(撞线状态与线脉搏的词 · 线待分流 / 派发确认只由机器线状态判)。
"""

from __future__ import annotations

import re
from datetime import date as date_type
from datetime import datetime
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Json

from src.db.line_ruling import validate_ruling
from src.db.pool import db_session

#: 能裁龙头的场次(夜里的研判场 · 对话);作战台两场不在内(DEC-283 K3 · 盘中不改底线输入)
SOURCE_TASKS = ("mainline_review", "adhoc")
#: 主导环节最多几个 · 每个环节最多几只票
MAX_SEGMENTS = 6
MAX_SEGMENT_CODES = 8
#: 交易时段(北京 · 含集合竞价与作战台开场):这段时间里拒裁(底线输入盘中不变)
#: 评审 LOW:「作战台拒」原只靠 source_task 标签 ⇒ 时钟窗从 08:30 起(上午场 08:40 开场 · 哨兵 07:30 ~ 08:30 不调本写口)
_SESSION = ((8, 30), (15, 0))
#: 席位种类(整链 1.5)
SEAT_KINDS = ("line", "emergent")
#: 线判断三值(整链 1.6)
LINE_VIEWS = ("延续", "分化", "转弱")
#: 线判断 / 证伪里不许出现的词(撞线状态 / 线脉搏 / 一致看多形态的名字)
LINE_VIEW_BANNED_WORDS = ("分歧", "退潮", "待分流")


def tier_ok(boards: int, max_boards: int) -> bool:
    """裁定龙头的板数够不够格(纯函数):≥ 最高板 − 1(线内最高一档).

    2026-10-30 撤原「且 ≥ 断板门槛 `LEADER_BREAK_MIN_BOARDS`(2)」:那是龙头断板读数的门槛(1 板票谈不上断板),
    借来当「谁能当龙头」⇒ 第一天的线(最高 1 板)一只都裁不了,风向标与主导环节落不了库、次日线前提复盘数不到环节扩散
    (10-29 夜 #499 商业航天 600118 被拒实证)· DEC-312 起龙头只是读数 · 断板门槛只留在 `leader_break` 里."""
    return boards >= max_boards - 1


def validate_leader_pick(leader_code: str, line_ups: list[dict[str, Any]]) -> dict[str, Any]:
    """裁定龙头 ∈ 那天归本线的涨停票 ∧ 板数在最高一档(纯函数)· 返那只票的涨停行;不合规抛 ValueError."""
    if not line_ups:
        raise ValueError("这条线那天没有归属涨停票 ⇒ 没有龙头可裁")
    by = {str(u.get("code")): u for u in line_ups}
    u = by.get(str(leader_code))
    if u is None:
        raise ValueError(
            f"{leader_code} 那天不是这条线的归属涨停票 —— 龙头只能从本线当天的涨停票里裁"
            f"(本线涨停 {len(by)} 只:{', '.join(sorted(by)[:12])})"
        )
    mx = max(int(x.get("limit_times") or 1) for x in line_ups)
    b = int(u.get("limit_times") or 1)
    if not tier_ok(b, mx):
        raise ValueError(
            f"{leader_code} 只有 {b} 板,本线最高 {mx} 板 —— 裁定龙头须在最高一档(≥ {max(1, mx - 1)} 板):"
            "龙头是这条线高度的读数,裁一只弱票读数就失真"
        )
    return u


def normalize_segments(segments: Any) -> list[dict[str, Any]]:
    """主导环节 [{name, codes}] 规范化(纯函数)· 不合规抛 ValueError."""
    if segments in (None, ""):
        return []
    if not isinstance(segments, list):
        raise ValueError("segments 须是列表 [{name, codes:[代码…]}]")
    if len(segments) > MAX_SEGMENTS:
        raise ValueError(f"segments 最多 {MAX_SEGMENTS} 个环节")
    out: list[dict[str, Any]] = []
    for s in segments:
        if not isinstance(s, dict):
            raise ValueError("segments 每项须是 {name, codes}")
        name = str(s.get("name") or "").strip()
        if not 2 <= len(name) <= 20:
            raise ValueError(f"环节名 2~20 字(收到 {name!r})")
        codes = [str(c).strip() for c in (s.get("codes") or []) if str(c or "").strip()]
        if not codes or len(codes) > MAX_SEGMENT_CODES:
            raise ValueError(f"环节「{name}」须列 1~{MAX_SEGMENT_CODES} 只代表票")
        bad = [c for c in codes if not re.fullmatch(r"\d{6}", c)]
        if bad:
            raise ValueError(f"环节「{name}」代码须 6 位:{bad[0]!r}")
        out.append({"name": name, "codes": sorted(set(codes), key=codes.index)})
    return out


def validate_line_view(view: Any, falsifier: Any) -> tuple[str | None, dict[str, Any] | None]:
    """线判断形状核(纯函数 · 整链 1.6)· 不写 ⇒ (None, None);写了就要机器可判的证伪 · 不合规抛 ValueError."""
    from src.fetch.market_state import LINE_VIEW_METRICS, LINE_VIEW_OPS

    if view in (None, ""):
        if falsifier not in (None, {}, ""):
            raise ValueError("传了 line_view_falsifier 却没写 line_view(延续 / 分化 / 转弱)")
        return None, None
    v = str(view).strip()
    if v not in LINE_VIEWS:
        raise ValueError(
            f"line_view 只认 {list(LINE_VIEWS)}(不用「分歧 / 退潮 / 待分流」—— 线待分流 / 派发确认只由机器线状态判)· 收到 {v!r}"
        )
    if not isinstance(falsifier, dict):
        raise ValueError(
            "写了 line_view 就要 line_view_falsifier = {metric: n_up | rank | max_board, op: < | <= | > | >=, value, text}"
            "(次日主线页按字面求值 · 例 {metric: 'n_up', op: '<', value: 4, text: '明天本线归属涨停 <4 家 ⇒ 延续判错'})"
        )
    m, op = str(falsifier.get("metric") or ""), str(falsifier.get("op") or "")
    try:
        val: float | None = float(str(falsifier.get("value")))
    except (TypeError, ValueError):
        val = None
    if m not in LINE_VIEW_METRICS or op not in LINE_VIEW_OPS or val is None:
        raise ValueError(
            f"line_view_falsifier 要 metric ∈ {list(LINE_VIEW_METRICS)} · op ∈ {list(LINE_VIEW_OPS)} · value 数字"
            f"(收到 {falsifier!r})"
        )
    text = str(falsifier.get("text") or "").strip()
    if len(text) < 6:
        raise ValueError("line_view_falsifier.text 写一句人话(≥6 字 · 证伪成立说明哪个判断错了)")
    bad = [w for w in LINE_VIEW_BANNED_WORDS if w in text]
    if bad:
        raise ValueError(f"line_view_falsifier.text 不用「{bad[0]}」字样(撞线状态 / 线脉搏的词)")
    return v, {"metric": m, "op": op, "value": val, "text": text[:200]}


def in_session(now: datetime) -> bool:
    """北京时间是否在不收裁定的时段(08:30 ~ 15:00 · 作战台开场 + 交易时段)· 纯函数."""
    (h0, m0), (h1, m1) = _SESSION
    hm = (now.hour, now.minute)
    return (h0, m0) <= hm < (h1, m1)


def load_leader_rulings(cur: Any, days: list[Any]) -> dict[Any, dict[str, dict[str, Any]]]:
    """若干数据日的龙头裁定 ⇒ {日: {cluster_key: 行}}(同日同线多场 ⇒ 最新一条)· 表缺 / 读失败 ⇒ 空(调用方退回机器龙头)."""
    if not days:
        return {}
    try:
        with cur.connection.transaction():
            cur.execute(
                "SELECT trade_date, cluster_key, cluster_id, cluster_name, leader_code, machine_leader_code, segments, "
                "evidence, falsifier, source_task, created_at FROM line_leader_ruling "
                "WHERE trade_date = ANY(%(days)s) ORDER BY created_at",
                {"days": list(days)},
            )
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 表缺(迁移前)/ 读失败 ⇒ 当没裁(机器龙头照用 · 不比现在更松)
        from src.core.logging import get_logger

        get_logger("db").warning(
            f"line_leader_ruling · 读裁定失败 ⇒ 按机器龙头 · {type(e).__name__}: {e!s:.120}"
        )
        return {}
    out: dict[Any, dict[str, dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(r["trade_date"], {})[str(r["cluster_key"])] = r
    return out


def _page_day(cur: Any, today: date_type) -> Any:
    cur.execute(
        "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %(t)s",
        {"t": today},
    )
    return (cur.fetchone() or {}).get("d")


# rule:line.leader_judged_branch
def record_line_leader(
    *,
    trade_date: date_type,
    leader_code: str,
    cluster_id: int | None = None,
    cluster_key: str | None = None,
    segments: Any = None,
    evidence: list[Any] | None = None,
    falsifier: str | None = None,
    source_task: str = "mainline_review",
    now: datetime | None = None,
    seat_kind: str = "line",
    line_view: str | None = None,
    line_view_falsifier: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """登记一次线龙头裁定(+ 可选线判断)· 返落库行 + 机器选的龙头(拒收抛 ValueError).

    `seat_kind='emergent'`(整链 1.5):线可不在主线页上 —— 只认当天冒头候选(`emergent_candidates_daily`)里的线 ·
    龙头填候选成员里的一只 · 不核板数档(还没成线)。`line_view` / `line_view_falsifier` 见 `validate_line_view`。"""
    from src.core.time_utils import now_cn, today_cn
    from src.db.line_ruling import resolve_line
    from src.fetch.direction_phase_leg_guard import _SQL_UPS_DAYS, line_leaders
    from src.fetch.home_line import load_homes

    if source_task not in SOURCE_TASKS:
        raise ValueError(
            f"source_task 必须 ∈ {SOURCE_TASKS}(作战台不能裁龙头:盘中底线的输入不许临时改 · DEC-283 K3)"
        )
    if in_session(now or now_cn()):
        raise ValueError(
            "交易时段与作战台在场时(08:30 ~ 15:00)不收龙头裁定 —— 盘中底线的输入不许临时改(DEC-283 K3);今晚研判场裁"
        )
    lc = str(leader_code or "").strip()
    if not re.fullmatch(r"\d{6}", lc):
        raise ValueError(f"leader_code 必须是 6 位股票代码,收到 {leader_code!r}")
    if cluster_id is None and not cluster_key:
        raise ValueError("给线:cluster_id(主线页簇 id)或 cluster_key")
    if seat_kind not in SEAT_KINDS:
        raise ValueError(
            f"seat_kind 必须 ∈ {SEAT_KINDS}(line 线席 · emergent 冒头席)· 收到 {seat_kind!r}"
        )
    view, vfz = validate_line_view(line_view, line_view_falsifier)
    segs = normalize_segments(segments)
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        page = _page_day(cur, today_cn())
        if trade_date != page:
            raise ValueError(
                f"trade_date={trade_date} 不对 —— 只能裁最新主线页那天(数据日 {page})的线龙头"
            )
        if seat_kind == "emergent":
            # rule:mainline.line_seats · 冒头席放宽「页上有涨停」(整链 1.5)
            return _record_emergent_seat(
                conn,
                cur,
                trade_date=trade_date,
                leader_code=lc,
                cluster_id=cluster_id,
                cluster_key=cluster_key,
                segs=segs,
                evidence=evidence,
                falsifier=falsifier,
                source_task=source_task,
                view=view,
                vfz=vfz,
            )
        line = resolve_line(cur, trade_date, cluster_id, cluster_key)
        ck = str(line["cluster_key"])
        ev, fz = validate_ruling(
            cluster_key=ck, is_none=False, evidence=evidence, falsifier=falsifier
        )
        cur.execute(
            "SELECT trade_date, cluster_id, cluster_key, cluster_name, labels, n_up, rank, hit_codes "
            "FROM market_mainline_daily WHERE trade_date = %(d)s",
            {"d": trade_date},
        )
        rows = [dict(r) for r in cur.fetchall()]
        cur.execute(_SQL_UPS_DAYS, {"days": [trade_date]})
        ups = [dict(u) for u in cur.fetchall()]
        seg_codes = {c for s in segs for c in s["codes"]}
        homes = load_homes(cur, rows, {str(u["code"]) for u in ups} | seg_codes | {lc}, trade_date)
        line_ups = [
            u for u in ups if (h := homes.get(str(u["code"]))) is not None and h.cluster_key == ck
        ]
        validate_leader_pick(lc, line_ups)
        mech = (line_leaders({trade_date: ups}, homes).get(trade_date) or {}).get(ck)
        off = sorted(c for c in seg_codes if (h := homes.get(c)) is None or h.cluster_key != ck)
        if off:
            raise ValueError(
                f"环节里的 {', '.join(off)} 那天不归这条线(归属 = 别线 / 无线)—— 环节只能列本线的票;"
                "归错了先用 record_line_ruling 裁归属"
            )
        cur.execute(
            _SQL_UPSERT,
            {
                "d": trade_date,
                "ck": ck,
                "cid": line["cluster_id"],
                "cn": line["cluster_name"],
                "lc": lc,
                "mc": (mech or {}).get("code"),
                "seg": Json(segs),
                "ev": Json(ev),
                "fz": fz,
                "st": source_task,
                "sk": "line",
                "lv": view,
                "lvf": Json(vfz) if vfz else None,
            },
        )
        out = dict(cur.fetchone() or {})
        conn.commit()
    out["trade_date"] = str(out.get("trade_date"))
    out["created_at"] = str(out.get("created_at"))
    same = (mech or {}).get("code") == lc
    out["effect"] = (
        ("确认机器龙头" if same else f"改裁:机器选 {(mech or {}).get('code')} · 裁定 {lc}")
        + " · 龙头只作读数(风向标 · 高度里的一个事实)· 派发 / 待分流看本线线状态,不按龙头核(DEC-312)"
        + (f" · 主导环节 {len(segs)} 个 ⇒ 庭交作战计划时机器核梯队覆盖" if segs else "")
        + (f" · 线判断「{view}」次日按证伪字面结算" if view else "")
    )
    return out


_SQL_UPSERT = """
INSERT INTO line_leader_ruling
  (trade_date, cluster_key, cluster_id, cluster_name, leader_code, machine_leader_code, segments,
   evidence, falsifier, source_task, seat_kind, line_view, line_view_falsifier)
VALUES (%(d)s, %(ck)s, %(cid)s, %(cn)s, %(lc)s, %(mc)s, %(seg)s, %(ev)s, %(fz)s, %(st)s, %(sk)s, %(lv)s, %(lvf)s)
ON CONFLICT (trade_date, cluster_key, source_task) DO UPDATE SET
  leader_code = EXCLUDED.leader_code, machine_leader_code = EXCLUDED.machine_leader_code,
  segments = EXCLUDED.segments, evidence = EXCLUDED.evidence, falsifier = EXCLUDED.falsifier,
  cluster_id = EXCLUDED.cluster_id, cluster_name = EXCLUDED.cluster_name, seat_kind = EXCLUDED.seat_kind,
  line_view = EXCLUDED.line_view, line_view_falsifier = EXCLUDED.line_view_falsifier, line_view_settle = NULL,
  created_at = now()
RETURNING id, trade_date, cluster_key, cluster_id, cluster_name, leader_code, machine_leader_code,
          segments, source_task, seat_kind, line_view, line_view_falsifier, created_at
"""


def _record_emergent_seat(
    conn: Any,
    cur: Any,
    *,
    trade_date: date_type,
    leader_code: str,
    cluster_id: int | None,
    cluster_key: str | None,
    segs: list[dict[str, Any]],
    evidence: list[Any] | None,
    falsifier: str | None,
    source_task: str,
    view: str | None,
    vfz: dict[str, Any] | None,
) -> dict[str, Any]:
    """冒头席(整链 1.5):线只认当天冒头候选 · 龙头 / 环节票 ∈ 候选成员 · 不核板数档(还没成线 · 没有高度)."""
    cand: dict[str, Any] | None = None
    try:
        with conn.transaction():
            if cluster_key:
                cur.execute(
                    "SELECT line_key, line_name, members, readings FROM emergent_candidates_daily "
                    "WHERE trade_date = %(d)s AND line_key = %(k)s",
                    {"d": trade_date, "k": str(cluster_key)},
                )
                cand = cur.fetchone()
            if cand is None and cluster_id is not None:
                cur.execute(
                    "SELECT e.line_key, e.line_name, e.members, e.readings FROM emergent_candidates_daily e "
                    "JOIN market_mainline_daily m ON m.trade_date = e.trade_date AND m.cluster_key = e.line_key "
                    "WHERE e.trade_date = %(d)s AND m.cluster_id = %(cid)s LIMIT 1",
                    {"d": trade_date, "cid": int(cluster_id)},
                )
                cand = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 表未迁 ⇒ 当没有候选(拒)
        raise ValueError(f"冒头候选表读失败({type(e).__name__})⇒ 冒头席裁不了") from e
    if cand is None:
        raise ValueError(
            f"{cluster_key or cluster_id} 不在 {trade_date} 的冒头候选里(emergent_candidates_daily)—— 冒头席只给当天冒头候选里的线;"
            "主线页上的线照常用 seat_kind='line'"
        )
    ck = str(cand["line_key"])
    members = {str(x) for x in (cand.get("members") or [])}
    if leader_code not in members:
        raise ValueError(
            f"{leader_code} 不在这条冒头线的候选成员里(归属涨停 ∪ 大涨不封 {len(members)} 只:{', '.join(sorted(members)[:12])})"
            "—— 冒头席的龙头填成员里市场在跟的那只"
        )
    off = sorted(c for s in segs for c in s["codes"] if c not in members)
    if off:
        raise ValueError(
            f"环节里的 {', '.join(off)} 不在这条冒头线的候选成员里 —— 环节只能列本线的票"
        )
    ev, fz = validate_ruling(cluster_key=ck, is_none=False, evidence=evidence, falsifier=falsifier)
    readings: dict[str, Any] = cand["readings"] if isinstance(cand.get("readings"), dict) else {}
    cid = readings.get("cluster_id") if readings.get("cluster_id") is not None else cluster_id
    cur.execute(
        _SQL_UPSERT,
        {
            "d": trade_date,
            "ck": ck,
            "cid": cid,
            "cn": cand.get("line_name"),
            "lc": leader_code,
            "mc": readings.get("leader_code"),
            "seg": Json(segs),
            "ev": Json(ev),
            "fz": fz,
            "st": source_task,
            "sk": "emergent",
            "lv": view,
            "lvf": Json(vfz) if vfz else None,
        },
    )
    out = dict(cur.fetchone() or {})
    conn.commit()
    out["trade_date"] = str(out.get("trade_date"))
    out["created_at"] = str(out.get("created_at"))
    out["effect"] = (
        "冒头席裁定(线未成线 · 不核板数档)· 只作读数 · 🔴 不进主攻(新线白天由机器认线叫醒、执行官当场判)"
        + (f" · 线判断「{view}」次日按证伪字面结算" if view else "")
    )
    return out


__all__ = [
    "LINE_VIEWS",
    "SEAT_KINDS",
    "validate_line_view",
    "MAX_SEGMENTS",
    "MAX_SEGMENT_CODES",
    "SOURCE_TASKS",
    "in_session",
    "load_leader_rulings",
    "normalize_segments",
    "record_line_leader",
    "tier_ok",
    "validate_leader_pick",
]
