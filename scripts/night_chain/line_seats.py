#!/usr/bin/env python
"""研判场排线席(DEC-330 B7 · 2026-11-06 用户(略)· 0-LLM · 只读)—— 市场主线席按线拆:今晚哪几条线各开一席.

为什么要它(`docs/audits/AUDIT-2026-11-06-task-reasoning-review.md` 发现 8):11-05 夜市场主线席一个子代理答 12 簇 + 3 掉榜簇
的六格 + 线龙头 + 前提自审 + 裁对照 10 锚 + 15 只 `mark_fast_track`,龙头 / 卡位 / 钱往哪迁每簇一行几句话;而钱在市场线上赚
(研究预判机器账 10-13 起:研判场主攻线 5 日超额按判断当晚收盘算 +5.92pp n 11 · 按次日开盘买主攻线篮子约 +3pp n 15
〔现查 @2026-11-12〕;线级最强票按判断当晚收盘价算次日超额 +4.29pp,按买得到的次日开盘价买 n 40 次日 −0.10pp、持有窗 −1.07pp
〔中位 −1.44 · 跑赢 45% · 另 N 笔开盘一字买不到 · 看对不等于买得到〕· 研究方向席最强票对同链 −0.82pp n 163)。
按线拆席后,每条可能下注的线有一个子代理只答这一条线;没开席的线照旧在全景席一行六格(功能一格不少 · 只改分量)。

口径(单一 · 纯函数 `pick_line_seats` · 用例 `tests/unit/test_line_seats.py` · 🔴 重大修复 W3 · 2026-11-23 · 设计稿 §14.6 B1 · DEC-338):
- 研判场 = 线卡的判断栏:**主线页前十与升温线每条一席**(`LINE_SEAT_PAGE_ROWS` = 夜版线卡同一个数 · 原 3~5 席上限与第 4、5 席
  「归属涨停 ≥3 ∨ 激活」门槛退);线 = 证据包「市场主线页」的题材行(`market_mainline_daily` · 数据日 = 庭日或之前最近一天 ·
  簇 id 跨日不变 · DEC-307)· 排序 = 页上 `#` 列;
- 不开线席(归全景席一行):读数 `ebb` · 行上没有簇 id;机器初判线待分流 / 派发确认的线**照开线席并必答裁状态**(DEC-341 · 包 B1 组 B10);
- 先排:**上一夜判明日主攻的线**(判断栏 `card_judgement` · 服务数据日的线卡 `attack=true` · 不再读作战计划 `lines` / `items`)今天还在页上的;
  上一夜没有线卡判断 ⇒ 不报错、按页上 # 排;判过而今天不在页上(掉榜)⇒ 列进 `prev_main_off_page` 交全景席结算;
- 前十之外的入席来源:**升温线**(冒头候选页 `emergent_candidates_daily` 里不在前十的线 · 自动入席 · 原「研判场 `--emergent` 点名」随冒头预案退 DEC-338)·
  状态 / 事件日历点名(`--named`)· 研究方向 `relation='lead'` 的线;页上没有的升温线 ⇒ 席名 `LINE_R_<词>`、席单标记 `seat_kind='rising'`(只是席单上的标记:这一席**只写线卡判断栏** `record_card_judgement(kind='line')`,线内角色写在 `roles` 里;**不调** `record_line_leader` —— 冒头席 `emergent` 随冒头预案退场(DEC-338)、写口拒收 · 裁定 C18)。

**线席读数四行**(每席印 · 只作研判场判断输入 · DEC-316 群体基率只作背景):在榜天数档(连续在前五 第 1 / 2~3 / 4~6 / ≥7 天)·
龙头开板次数 · 新爆线标记(今天归属涨停 ≥ 自身 20 日均 × 6)· 线内成员位置与获利盘分布(`line_burst.chip_dist_line`)。

用法(研判场 §1 排席时跑 · 表贴进 ckpt · `LINE_SEATS:` 那一行并进 `EXPECTED_SEATS`):
    uv run python scripts/night_chain/line_seats.py --court-day 2026-11-05
    uv run python scripts/night_chain/line_seats.py --court-day 2026-11-05 --json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

#: 线席盖主线页前几名(重大修复 W3 · 设计稿 §14.6 B1「主线页前十与升温线每条一席」· 与夜版线卡同一个数
#: `src/fetch/object_cards.NIGHT_LINE_PAGE_ROWS` · 原 3~5 席上限与第 4、5 席「归属涨停 ≥3 ∨ 激活」门槛退)
from src.fetch.object_cards import NIGHT_LINE_PAGE_ROWS as LINE_SEAT_PAGE_ROWS  # noqa: E402

#: 页上还没成线的升温线席在席单上的标记(只是标记 · 不是 `record_line_leader` 的入参:这一席只写线卡判断栏 · 裁定 C18)
RISING_SEAT_KIND = "rising"
#: 读数为这些相位的线不开线席(先手位写「不进」)
HOLD_PHASES = frozenset({"ebb"})
SEAT_PREFIX = "LINE_"
#: 页上前十之外的入席来源 · 排席时的先后(升温线 = 冒头候选页里不在前十的线 · 自动入席,不再要研判场点名)
NEW_SOURCES: tuple[str, ...] = ("heating", "named", "research_lead")
_NEW_SOURCE_CN = {
    "heating": "升温线(冒头候选页 · 不在主线页前十)",
    "named": "状态 / 事件日历点名",
    "research_lead": "研究方向先手(relation=lead)",
}
_SEAT_BAD_CHARS = set(r':\/*?"<>|“”‘’ 	')


def seat_key(cluster_id: int) -> str:
    return f"{SEAT_PREFIX}{int(cluster_id)}"


def seat_key_for(cluster_id: int | None, line_key: str | None) -> str:
    """有页上簇 id ⇒ `LINE_<id>`;没有(冒头临时线 `reason:<词>`)⇒ `LINE_R_<词>`(文件名安全)."""
    if cluster_id is not None:
        return seat_key(int(cluster_id))
    w = str(line_key or "").split(":", 1)[-1]
    w = "".join(ch for ch in w if ch not in _SEAT_BAD_CHARS) or "x"
    return f"{SEAT_PREFIX}R_{w}"


#: 🔴 DEC-341 · 包 B1 组 B10:两张榜各取前几名开席(簇优先 · 板块 · 没入簇的原因词线 · B 类起步值)
BOARD_SEAT_N = 5
_KIND_CN = {"cluster": "题材簇", "board": "板块", "reason": "原因词线"}
_STATE_CN = {
    "normal": "正常",
    "pending_split": "待分流",
    "distribution": "派发确认",
    "reaccumulate": "再吸筹",
    "unknown": "读不到",
}


def seat_key_obj(key: str) -> str:
    """簇 / 板块对象的席名(文件名安全):`LINE_C_<簇码>` · `LINE_B_<板块名>`;原因词线照旧 `seat_key_for`."""
    kind, _, name = str(key).partition(":")
    if kind not in ("cluster", "board"):
        return seat_key_for(None, key)
    w = "".join(ch for ch in name if ch not in _SEAT_BAD_CHARS) or "x"
    return f"{SEAT_PREFIX}{'C' if kind == 'cluster' else 'B'}_{w}"


# rule:mainline.line_seats
# rule:rank.two_boards
def board_seats(
    conn: Any, data_day: date, seated_keys: set[str]
) -> tuple[list[dict[str, Any]], list[str]]:
    """两张榜(数据日收盘那一拍 · `line_facts.strength_board` / `capacity_board`)上的对象开席 ⇒ (新增席, 说明).

    对象 = 有效簇 ∪ 板块 ∪ 没入簇的原因词线(簇优先排在前面);被拦的(派发确认)**照开席并必答裁状态**(不占榜上名额 ·
    席上标「被拦」);已经按主线页开过席的原因词线不重复。状态一律读 `desk_floors.object_state`(机器初判 ‖ 模型裁定并排)。"""
    from datetime import datetime, time, timedelta, timezone

    from src.db.desk_floors import object_state
    from src.fetch.line_facts import capacity_board, strength_board

    at = datetime.combine(data_day, time(15, 0), tzinfo=timezone(timedelta(hours=8)))
    notes: list[str] = []
    picked: dict[str, dict[str, Any]] = {}
    for name, fn in (("强度榜", strength_board), ("容量榜", capacity_board)):
        try:
            b = fn(conn, at, BOARD_SEAT_N)
        except Exception as e:  # noqa: BLE001 · 榜读不到 ⇒ 只按主线页开席(如实记)
            notes.append(f"{name}读不到({type(e).__name__}: {e!s:.80})⇒ 只按主线页开席")
            continue
        if b.get("why"):
            notes.append(f"{name}:{b['why']}")
        for r in [*(b.get("rows") or []), *(b.get("blocked") or [])]:
            k = str(r["object_key"])
            if k in seated_keys:
                continue
            x = picked.setdefault(
                k,
                {
                    "seat": seat_key_obj(k),
                    "cluster_id": None,
                    "line_key": k,
                    "kind": r["object_kind"],
                    "name": r.get("name") or k.split(":", 1)[-1],
                    "rank": None,
                    "n_up": r.get("n_sealed"),
                    "phase": None,
                    "why": "",
                    "seat_kind": "board_object",
                },
            )
            tag = f"{name} #{r['rank']}" if r.get("rank") else f"{name} · 被拦(派发确认 · 不占名额)"
            x["why"] = " · ".join(t for t in (x["why"], tag) if t)
    order = {"cluster": 0, "board": 1, "reason": 2}
    out = sorted(picked.values(), key=lambda x: (order.get(x["kind"], 9), x["line_key"]))
    for x in out:
        o = object_state(conn, x["line_key"], at)
        x["state"] = o["state"]
        x["state_source"] = "model" if o.get("source") == "model" else "machine"
        x["machine_state"] = o.get("machine_state")
        x["why"] = f"{_KIND_CN.get(x['kind'], x['kind'])} · {x['why']}"
    return out, notes


def cluster_proposals_page(conn: Any, data_day: date) -> list[str]:
    """数据日的机器簇提议(三样依据并排 · 研判场逐个认:merge / split / rename / reject)⇒ 一行一条."""
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT proposal_code, name, member_lines, n_codes, cooccur, overlap, corr20 FROM theme_cluster_proposal_daily "
            "WHERE trade_date = %s ORDER BY proposal_code",
            (data_day,),
        )
        rows = cur.fetchall()
    return [
        f"{r['proposal_code']} {r['name']} · {' + '.join(r['member_lines'])} · {r['n_codes']} 只 · "
        f"共现 {r['cooccur']} · 重合 {r['overlap']} · 近 20 日同涨跌 {r['corr20']}(机器提议 · 认不认归你)"
        for r in rows
    ]


# rule:mainline.line_seats
def pick_line_seats(
    rows: Iterable[Mapping[str, Any]],
    *,
    prev_main: Iterable[int],
    page_rows: int = LINE_SEAT_PAGE_ROWS,
    extra: Iterable[Mapping[str, Any]] = (),
) -> dict[str, list[dict[str, Any]]]:
    """今晚的线席(纯函数 · 重大修复 W3:盖主线页前十与升温线 · 每条一席 · 没有席数上限与家数门槛).

    `rows` = 主线页当日行(含 `rank` · `cluster_id` · `cluster_name` · `n_up` · `phase_reading`)·
    `prev_main` = 上一夜线卡判断里 `attack=true` 的线的簇 id(读判断栏)。
    排序:上一夜判明日主攻的线(今天还在页上)→ 页上前 `page_rows` 名按 `#` → 新来源(升温线 · 点名 · 研究先手)。
    `ebb` / 行上没有簇 id 的页上线不开(归全景席一行六格);机器初判线待分流 / 派发确认的线照开席、必答裁状态(DEC-341 · B10)。
    返 {seats, rest, prev_main_off_page, dropped}:`dropped` = 点名(`named`)而没开席的线 [{source, line, why, full=False}]。
    升温线页上没有(还没成线)⇒ 席名 `LINE_R_<词>`、席单标记 `seat_kind='rising'`(这一席只写线卡判断栏、不调 `record_line_leader` · 裁定 C18)。
    """
    ordered = sorted(rows, key=lambda r: int(r.get("rank") or 10**6))
    prev = [int(c) for c in prev_main]
    prev_set = set(prev)
    on_page = {int(r["cluster_id"]) for r in ordered if r.get("cluster_id") is not None}

    def _brief(r: Mapping[str, Any], why: str, kind: str = "line") -> dict[str, Any]:
        cid = r.get("cluster_id")
        return {
            "seat": seat_key(cid) if cid is not None else None,
            "cluster_id": None if cid is None else int(cid),
            "cluster_key": r.get("cluster_key"),
            "name": str(r.get("cluster_name") or ""),
            "rank": r.get("rank"),
            "n_up": int(r.get("n_up") or 0),
            "phase": r.get("phase_reading"),
            "why": why,
            "seat_kind": kind,
        }

    def _block(r: Mapping[str, Any]) -> str | None:
        cid = r.get("cluster_id")
        if cid is None:
            return "行上无簇 id(写口要它)"
        if str(r.get("phase_reading") or "") in HOLD_PHASES:
            return f"读数 {r.get('phase_reading')}(先手位不进)"
        return None

    top = [r for r in ordered if int(r.get("rank") or 10**6) <= page_rows]
    seats: list[dict[str, Any]] = []
    taken: set[int] = set()
    taken_keys: set[str] = set()
    rest: list[dict[str, Any]] = []

    def _take(r: Mapping[str, Any], why: str) -> None:
        seats.append(_brief(r, why))
        taken.add(int(r["cluster_id"]))
        if r.get("cluster_key"):
            taken_keys.add(str(r["cluster_key"]))

    for r in ordered:
        if (
            r.get("cluster_id") is not None
            and int(r["cluster_id"]) in prev_set
            and _block(r) is None
        ):
            _take(r, "上一夜判明日主攻 · 今天还在页上")
    for r in top:
        b = _block(r)
        if b is not None:
            rest.append({**_brief(r, b), "seat": None})
        elif int(r["cluster_id"]) not in taken:
            _take(r, f"页上 # {r.get('rank')}(主线页前 {page_rows})")
    by_cid = {int(r["cluster_id"]): r for r in ordered if r.get("cluster_id") is not None}
    by_key = {str(r.get("cluster_key")): r for r in ordered if r.get("cluster_key")}
    dropped: list[dict[str, Any]] = []
    for src in NEW_SOURCES:
        for x in extra:
            if str(x.get("source")) != src:
                continue
            cid = x.get("cluster_id")
            row = (
                by_cid.get(int(cid))
                if cid is not None
                else by_key.get(str(x.get("cluster_key") or ""))
            )
            label = _NEW_SOURCE_CN.get(src, src) + (f" · {x.get('why')}" if x.get("why") else "")
            if row is not None and row.get("cluster_id") is not None:
                if int(row["cluster_id"]) in taken:
                    continue
                b = _block(row)
                if b is not None:
                    if src == "named":
                        dropped.append(
                            {
                                "source": src,
                                "line": f"{row.get('cluster_id')} {row.get('cluster_name')}",
                                "why": b + " · 归全景席一行",
                                "full": False,
                            }
                        )
                    continue
                _take(row, label)
                seats[-1]["source"] = src
                continue
            k = str(x.get("cluster_key") or "")
            if src != "heating" or not k or k in taken_keys:
                if src == "named":
                    dropped.append(
                        {
                            "source": src,
                            "line": str(x.get("cluster_key") or x.get("cluster_id") or "?"),
                            "why": "不在当天主线页上(点名的线要在页上 · 交全景席一行)",
                            "full": False,
                        }
                    )
                continue
            taken_keys.add(k)
            seats.append(
                {
                    "seat": seat_key_for(None, k),
                    "cluster_id": None,
                    "cluster_key": k,
                    "name": str(x.get("name") or k.split(":", 1)[-1]),
                    "rank": None,
                    "n_up": int(x.get("n_up") or 0),
                    "phase": None,
                    "why": label + " · 页上未成线",
                    "seat_kind": RISING_SEAT_KIND,
                    "source": src,
                }
            )
    seen_rest = {x.get("cluster_id") for x in rest}
    for r in ordered:
        cid = r.get("cluster_id")
        if (
            int(r.get("rank") or 10**6) <= page_rows
            or (cid is not None and int(cid) in taken)
            or cid in seen_rest
        ):
            continue
        if r.get("cluster_key") and str(r["cluster_key"]) in taken_keys:
            continue
        b = _block(r)
        rest.append(
            {
                **_brief(
                    r, b or f"主线页第 {r.get('rank')} 名(前 {page_rows} 名之外 · 不是升温线)"
                ),
                "seat": None,
            }
        )
    rest.sort(key=lambda x: int(x.get("rank") or 10**6))
    off_page = [{"cluster_id": c} for c in prev if c not in on_page]
    return {"seats": seats, "rest": rest, "prev_main_off_page": off_page, "dropped": dropped}


def dropped_notes(dropped: Iterable[Mapping[str, Any]]) -> list[str]:
    """研判场点名了而没开席的线 ⇒ 打印句(纯函数 · 主程序前缀 ⚠)· 没有席数上限之后不会再有「席满」."""
    return [f"--named {d.get('line')} 没开席:{d.get('why')} ⇒ 不开线席" for d in dropped]


def load_inputs(conn: Any, court_day: date) -> dict[str, Any]:
    """主线页当日行 + 上一夜判明日主攻的线(只读 · 与证据包「市场主线页」同一批读口 · 机器线状态不再在这里读:待分流 / 派发确认的线照开席 · M112).

    🔴 重大修复 W3:「上一夜主攻线」不再读作战计划的 `lines` / `items`(线级授权随夜里买单退),改读判断栏 ——
    服务数据日的线卡判断(`card_judgement` · `service_date` = 数据日 · `attack=true`)。上一夜没有线卡判断 ⇒ 空(不报错 · 按页上 # 排)。
    """
    from psycopg.rows import dict_row

    from src.db.card_judgement import list_judgements
    from src.fetch.market_mainline_daily import TOP_N, activation_cell

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %s",
            (court_day,),
        )
        got = cur.fetchone()
        data_day = got.get("d") if got else None
        if data_day is None:
            return {
                "data_day": None,
                "rows": [],
                "all_rows": [],
                "prev_main": [],
                "prev_names": {},
                "prev_off_page": [],
            }
        cur.execute(
            "SELECT rank, cluster_id, cluster_key, cluster_name, labels, n_up, max_board, leader_first_time, "
            "premium_yesterday, streak_days, phase_reading, leader_code, leader_open_times, hit_codes, surge_codes "
            "FROM market_mainline_daily WHERE trade_date = %s ORDER BY rank",
            (data_day,),
        )
        all_rows = [dict(r) for r in cur.fetchall()]
        rows = all_rows[:TOP_N]
        for r in all_rows:
            r["activated"] = activation_cell(r).startswith("✓")
    attack = [
        str(j["object_key"])
        for j in list_judgements(conn, service_date=data_day, kind="line")
        if (j.get("fields") or {}).get("attack") is True
    ]
    by_key = {str(r.get("cluster_key")): r for r in all_rows if r.get("cluster_key")}
    prev_main: list[int] = []
    prev_names: dict[int, str] = {}
    prev_off_page: list[dict[str, Any]] = []
    for k in attack:
        pr = by_key.get(k)
        if pr is None or pr.get("cluster_id") is None:
            prev_off_page.append(
                {"cluster_id": None, "cluster_key": k, "name": k.split(":", 1)[-1]}
            )
            continue
        if int(pr["cluster_id"]) not in prev_main:
            prev_main.append(int(pr["cluster_id"]))
            prev_names[int(pr["cluster_id"])] = str(pr.get("cluster_name") or "")
    return {
        "data_day": data_day,
        "rows": rows,
        "all_rows": all_rows,
        "prev_main": prev_main,
        "prev_names": prev_names,
        "prev_off_page": prev_off_page,
    }


def load_extra_sources(
    conn: Any,
    data_day: date,
    *,
    named: list[str],
    all_rows: list[dict[str, Any]],
    court_day: date | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """前十之外的入席来源:升温线(冒头候选页里不在主线页前十的线 · 自动)· 状态 / 事件点名 · 研究方向先手 ⇒ ([extra…], [提示…])(每路读失败只少一路).

    研究方向先手只认**没过期**的关系标签(2026-11-23 回修 N6):方向 / 环节标签满 3 个交易日没重判即过期、只印不进规则
    (`src.core.stage_words.label_expired` · 同一把尺)—— 判断日 `relations_as_of` 到庭日 `court_day`(没传按数据日)
    的交易日数;过期的不开席,在提示里点名。
    """
    from psycopg.rows import dict_row

    from src.core.stage_words import LABEL_STALE_TD, age_text, label_expired

    today = court_day or data_day
    notes: list[str] = []
    extra: list[dict[str, Any]] = []
    rows_by_key = {str(r.get("cluster_key")): r for r in all_rows}
    with conn.cursor(row_factory=dict_row) as cur:
        try:
            with conn.transaction():
                cur.execute(
                    "SELECT line_key, line_name, readings FROM emergent_candidates_daily WHERE trade_date = %s ORDER BY line_key",
                    (data_day,),
                )
                cands = [dict(r) for r in cur.fetchall()]
        except Exception as e:  # noqa: BLE001
            cands = []
            notes.append(f"冒头候选页读失败({type(e).__name__})⇒ 升温线这一路没开")
        for c in cands:
            k = str(c["line_key"])
            row = rows_by_key.get(k)
            if row is not None and int(row.get("rank") or 10**6) <= LINE_SEAT_PAGE_ROWS:
                continue  # 已在前十
            rd: dict[str, Any] = c["readings"] if isinstance(c.get("readings"), dict) else {}
            extra.append(
                {
                    "source": "heating",
                    "cluster_key": k,
                    "cluster_id": (row or {}).get("cluster_id"),
                    "name": c.get("line_name"),
                    "n_up": rd.get("n_up"),
                }
            )
        for x in named:
            if x.isdigit():
                extra.append({"source": "named", "cluster_id": int(x)})
            else:
                extra.append({"source": "named", "cluster_key": x})
        try:
            with conn.transaction():
                cur.execute(
                    "SELECT direction_key, relations_as_of, rel->>'cluster_id' AS cid, rel->>'line_name' AS name "
                    "FROM active_directions, jsonb_array_elements(COALESCE(line_relations, '[]'::jsonb)) rel "
                    "WHERE status = 'active' AND rel->>'relation' = 'lead' ORDER BY direction_key"
                )
                stale: list[str] = []
                for r in cur.fetchall():
                    if not (r["cid"] and str(r["cid"]).isdigit()):
                        continue
                    if label_expired(r["relations_as_of"], today):
                        # 过期标签只印不进规则 ⇒ 不拿它开席(方向席今晚重判后,明晚这一路自然恢复)
                        stale.append(
                            f"{r['direction_key']} → #{r['cid']} {r['name'] or ''}".strip()
                            + f" {age_text(r['relations_as_of'], today)}"
                        )
                        continue
                    extra.append(
                        {
                            "source": "research_lead",
                            "cluster_id": int(r["cid"]),
                            "name": r["name"],
                            "why": str(r["direction_key"]),
                        }
                    )
                if stale:
                    notes.append(
                        f"研究方向先手:{len(stale)} 条关系标签已过期(满 {LABEL_STALE_TD} 个交易日没重判 · 只印不进规则)"
                        f"⇒ 不开席:{';'.join(stale[:8])}" + (" …" if len(stale) > 8 else "")
                    )
        except Exception as e:  # noqa: BLE001
            notes.append(f"研究方向先手关系读失败({type(e).__name__})⇒ 这一路没开")
    return extra, notes


def seat_readings(
    conn: Any, data_day: date, seats: list[dict[str, Any]], all_rows: list[dict[str, Any]]
) -> dict[str, list[str]]:
    """每席四行读数(整链 1.5)· {席名: [在榜 / 龙头开板 / 新爆线 一行, 筹码分布一行]}(读失败 ⇒ 该席印失败一句)."""
    from psycopg.rows import dict_row

    from src.analytics.line_burst import (
        burst_line,
        chip_dist_line,
        load_line_burst,
        load_line_chip_dist,
    )

    out: dict[str, list[str]] = {}
    keys = [str(s.get("cluster_key")) for s in seats if s.get("cluster_key")]
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            burst = load_line_burst(
                cur,
                data_day,
                keys,
                rows=[r for r in all_rows if str(r.get("cluster_key")) in set(keys)],
            )
            members: dict[str, set[str]] = {}
            rows_by_key = {str(r.get("cluster_key")): r for r in all_rows}
            for k in keys:
                r = rows_by_key.get(k) or {}
                mem = {
                    str(h.get("code"))
                    for h in r.get("hit_codes") or []
                    if isinstance(h, dict) and not h.get("member_only")
                }
                mem |= {
                    str((x or {}).get("code"))
                    for x in r.get("surge_codes") or []
                    if (x or {}).get("code")
                }
                members[k] = mem
            missing = [k for k in keys if not members.get(k)]
            if missing:
                with conn.transaction():
                    cur.execute(
                        "SELECT line_key, members FROM emergent_candidates_daily WHERE trade_date = %s AND line_key = ANY(%s)",
                        (data_day, missing),
                    )
                    for r in cur.fetchall():
                        members[str(r["line_key"])] = {str(x) for x in r["members"] or []}
            chips = load_line_chip_dist(cur, data_day, members)
    except Exception as e:  # noqa: BLE001
        return {str(s.get("seat")): [f"线席读数读失败({type(e).__name__})"] for s in seats}
    for s in seats:
        k = str(s.get("cluster_key") or "")
        b = burst.get(k)
        out[str(s.get("seat"))] = [
            burst_line(b) if b else "在榜 / 龙头开板 / 新爆线:页上未成线(冒头席 · 无读数)",
            chip_dist_line(chips.get(k)),
        ]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--court-day", required=True, help="庭日 YYYY-MM-DD")
    ap.add_argument("--json", action="store_true")
    ap.add_argument(
        "--emergent",
        nargs="*",
        default=[],
        help="🪦 已退役(冒头点名随冒头预案退场 · W3):升温线自动入席 · 传了照收、不起作用、印一句提示",
    )
    ap.add_argument(
        "--named", nargs="*", default=[], help="状态 / 事件日历点名的线(簇 id 或 line_key)"
    )
    a = ap.parse_args(argv)

    from src.db.pool import db_session

    court_day = date.fromisoformat(a.court_day)
    with db_session() as conn:
        inp = load_inputs(conn, court_day)
        extra: list[dict[str, Any]] = []
        notes: list[str] = []
        if a.emergent:
            notes.append(
                "--emergent 已退役(冒头点名随冒头预案退场):冒头候选页里不在主线页前十的线已自动作升温线入席 · 这次传的名单不起作用"
            )
        if inp["data_day"] is not None:
            extra, more = load_extra_sources(
                conn,
                inp["data_day"],
                named=list(a.named),
                all_rows=inp["all_rows"],
                court_day=court_day,
            )
            notes += more
        # 🔴 DEC-341 · 包 B1 组 B10:机器初判待分流 / 派发确认的线**照开线席并必答裁状态**(M112 · 原 `held` 剔席那支死分支 DEC-342 删)
        res = pick_line_seats(inp["all_rows"], prev_main=inp["prev_main"], extra=extra)
        notes += dropped_notes(res["dropped"])
        proposals: list[str] = []
        if inp["data_day"] is not None:
            from src.db.desk_floors import object_state

            seated = {str(s.get("line_key") or "") for s in res["seats"]}
            more_seats, more_notes = board_seats(conn, inp["data_day"], seated)
            res["seats"] += more_seats
            notes += more_notes
            for s in res["seats"]:
                if "state" not in s and s.get("line_key"):
                    from datetime import datetime, time, timedelta, timezone

                    o = object_state(
                        conn,
                        str(s["line_key"]),
                        datetime.combine(
                            inp["data_day"], time(15, 0), tzinfo=timezone(timedelta(hours=8))
                        ),
                    )
                    s["state"], s["machine_state"] = o["state"], o.get("machine_state")
                    s["state_source"] = "model" if o.get("source") == "model" else "machine"
            try:
                proposals = cluster_proposals_page(conn, inp["data_day"])
            except Exception as e:  # noqa: BLE001 · 提议表读不到 ⇒ 如实记
                notes.append(f"簇提议读不到({type(e).__name__})")
        readings = (
            seat_readings(conn, inp["data_day"], res["seats"], inp["all_rows"])
            if inp["data_day"]
            else {}
        )
    for x in res["prev_main_off_page"]:
        x["name"] = inp["prev_names"].get(int(x["cluster_id"]), "")
    res["prev_main_off_page"] += inp.get("prev_off_page") or []
    if a.json:
        print(
            json.dumps(
                {
                    "data_day": str(inp["data_day"]),
                    **res,
                    "readings": readings,
                    "notes": notes,
                    "cluster_proposals": proposals,
                },
                ensure_ascii=False,
                indent=1,
                default=str,
            )
        )
        return 0
    print(
        f"线席 @庭日 {court_day} · 数据日 {inp['data_day']} · 开 {len(res['seats'])} 条"
        f"(口径:主线页前 {LINE_SEAT_PAGE_ROWS} 名与升温线每条一席 · 重大修复 W3 · 设计稿 §14.6 B1)"
    )
    print("| 席 | 簇 id | 线 | # | 家数 | 读数 | 状态(机器初判 ‖ 生效)| 为什么开 |")
    print("|---|---:|---|---:|---:|---|---|---|")
    for s in res["seats"]:
        stt = (
            f"{_STATE_CN.get(str(s.get('machine_state')), s.get('machine_state') or '—')} ‖ "
            f"{_STATE_CN.get(str(s.get('state')), s.get('state') or '—')}"
            + ("(模型裁定)" if s.get("state_source") == "model" else "")
        )
        print(
            f"| `{s['seat']}` | {s['cluster_id']} | {s['name']} | {s['rank']} | {s['n_up']} | {s['phase'] or '—'} | {stt} | {s['why']} |"
        )
    print(f"LINE_SEATS: [{', '.join(s['seat'] for s in res['seats'])}]")
    if readings:
        print("线席读数(只作研判场判断输入 · 群体基率只作背景):")
        for s in res["seats"]:
            print(
                f"- `{s['seat']}` {s['name']}"
                + (
                    " · 升温线页上未成线(只写线卡判断栏 · 不调 record_line_leader)"
                    if s.get("seat_kind") == RISING_SEAT_KIND
                    else ""
                )
            )
            for ln in readings.get(str(s["seat"])) or []:
                print(f"  - {ln}")
    if proposals:
        print("CLUSTER_PROPOSALS(机器簇提议 · 逐个认 record_cluster_ruling):")
        for ln in proposals:
            print(f"- {ln}")
    for n in notes:
        print(f"⚠ {n}")
    if res["rest"]:
        print("全景席一行六格(没开线席):")
        for r in res["rest"]:
            print(f"- #{r['rank']} {r['cluster_id']} {r['name']} · {r['n_up']} 家 · {r['why']}")
    if res["prev_main_off_page"]:
        print(
            "上一夜判明日主攻的线今天不在页上(掉榜 · 交全景席结算 / 前提自审):"
            + " / ".join(
                f"{x.get('cluster_id') or x.get('cluster_key')} {x['name']}"
                for x in res["prev_main_off_page"]
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
