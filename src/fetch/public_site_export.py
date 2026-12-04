"""公开网站取数口(只读 · 0 LLM):只输出全市场层面的读数,不含任何个股、账户、持仓、决策。

守的对象 = yorklog.me 的「盘中回放 / 信号灯 / 题材热度 / 资金跷跷板 / 亮灯之后 / 系统打分」版块(铁律 53:网站撤掉这些版块 ⇒ 本件是死件)。
作业 `public_site_export` 每 20 分钟写一次 `var/public_site/site_extra.json`;网站发布机远程只读这个文件
(远程会话读不到数据库口令,所以必须在本机生成)。新增公开字段只改这一个文件。
手动跑:uv run python -m src.fetch.public_site_export
"""

from __future__ import annotations

import io
import json
import re
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

from src.db.job_receipts import note_receipt
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

ROOT = Path(__file__).resolve().parents[2]
#: 网站发布机读的就是这个相对路径(改路径要同时改发布机的取数脚本)
OUT_PATH = ROOT / "var" / "public_site" / "site_extra.json"
#: 出现它 = 有个股代码混进了公开件
_STOCK_CODE = re.compile(r"(?<!\d)(?:[036]\d{5}|[489]\d{5})(?!\d)")

BJ = ZoneInfo("Asia/Shanghai")

#: 信号灯:内部键 → 对外大白话。只列这些键,别的读数一律不出。
LOSS_LAMPS = (
    ("breadth_low", "多数股票在跌"),
    ("limit_down", "跌停偏多"),
    ("premium_neg", "昨天涨停的今天亏钱"),
    ("blowup_high", "炸板偏多"),
    ("high_loss", "高位股在亏"),
)
WIN_LAMPS = (
    ("limit_up_many", "涨停家数多"),
    ("promote_high", "连板晋级顺"),
    ("premium_high", "昨天涨停的今天赚钱"),
    ("blowup_low", "封板稳"),
    ("high_ladder", "连板高度打开"),
    ("amount_up", "成交放量"),
)


def _num(v, digits=2):
    if v is None:
        return None
    return round(float(v), digits)


def _intraday(cur) -> dict:
    cur.execute(
        """
        with d as (select max(trade_date) td from market_snapshot_5min)
        select trade_date, tick_ts, count(*) n,
               count(*) filter (where pct_change > 0) up,
               count(*) filter (where pct_change < 0) down,
               count(*) filter (where limit_up is not null and price >= limit_up - 0.001) lu,
               count(*) filter (where limit_down is not null and price <= limit_down + 0.001) ld,
               percentile_cont(0.5) within group (order by pct_change) med
        from market_snapshot_5min, d
        where trade_date = d.td
        group by 1, 2 order by 2
        """
    )
    rows = [r for r in cur.fetchall() if r["n"] > 4000]  # 不足全市场的残缺拍不画
    return {
        "date": rows[-1]["trade_date"] if rows else None,
        "ticks": [
            {
                "t": r["tick_ts"].astimezone(BJ).strftime("%H:%M"),
                "up": r["up"],
                "down": r["down"],
                "lu": r["lu"],
                "ld": r["ld"],
                "med": _num(r["med"]),
            }
            for r in rows
        ],
    }


def _lamps(cur) -> dict:
    cur.execute(
        "select as_of_date, loss_hits, win_hits, loss_n, win_n, readings "
        "from env_gear_daily order by as_of_date desc, computed_at desc limit 200"
    )
    by_day: dict[date, dict] = {}
    for r in cur.fetchall():
        by_day.setdefault(r["as_of_date"], r)
    days = sorted(by_day)[-60:]
    if not days:
        return {"date": None}
    last = by_day[days[-1]]
    rd = last["readings"] or {}
    pick = {
        "limit_up": rd.get("涨停家数"),
        "limit_down": rd.get("跌停家数"),
        "up_share_pct": _num((rd.get("上涨占比") or 0) * 100, 1)
        if rd.get("上涨占比") is not None
        else None,
        "yesterday_limit_pct": _num(rd.get("昨停溢价")),
        "promote_pct": _num((rd.get("1→2晋级率") or 0) * 100, 1)
        if rd.get("1→2晋级率") is not None
        else None,
        "blowup_pct": _num((rd.get("炸板率") or 0) * 100, 1)
        if rd.get("炸板率") is not None
        else None,
        "top_board": rd.get("最高板"),
    }
    return {
        "date": days[-1],
        "loss": [{"name": n, "on": bool((last["loss_hits"] or {}).get(k))} for k, n in LOSS_LAMPS],
        "win": [{"name": n, "on": bool((last["win_hits"] or {}).get(k))} for k, n in WIN_LAMPS],
        "loss_n": last["loss_n"],
        "win_n": last["win_n"],
        "readings": pick,
        "history": [{"d": d, "loss": by_day[d]["loss_n"], "win": by_day[d]["win_n"]} for d in days],
    }


def _themes(cur) -> dict:
    cur.execute("select trade_date from limit_cpt_daily order by trade_date desc limit 1")
    row = cur.fetchone()
    if not row:
        return {"date": None, "items": []}
    cur.execute(
        "select name, up_nums, days from limit_cpt_daily where trade_date = %s "
        "order by up_nums desc nulls last, days desc nulls last limit 8",
        (row["trade_date"],),
    )
    return {
        "date": row["trade_date"],
        "items": [
            {"name": r["name"], "limit_ups": r["up_nums"], "days": r["days"]}
            for r in cur.fetchall()
        ],
    }


def _seesaw(cur) -> dict:
    cur.execute("select max(trade_date) d from seesaw_pairs_daily")
    d = cur.fetchone()["d"]
    if d is None:
        return {"date": None, "pairs": []}
    cur.execute(
        "select a_name, b_name, corr20 from seesaw_pairs_daily "
        "where trade_date = %s and direction = 'opposite' order by corr20 asc limit 4",
        (d,),
    )
    return {
        "date": d,
        "pairs": [
            {"a": r["a_name"], "b": r["b_name"], "corr": _num(r["corr20"])} for r in cur.fetchall()
        ],
    }


def _after_lamps(cur) -> dict:
    """亮几盏亏钱灯之后,中证 1000 往后 1 天 / 5 天怎么走。只用已经走完的日子。"""
    cur.execute(
        """
        with g as (
          select distinct on (as_of_date) as_of_date d, loss_n
          from env_gear_daily order by as_of_date, computed_at desc
        ), b as (
          select trade_date d, close,
                 lead(close, 1) over (order by trade_date) c1,
                 lead(close, 5) over (order by trade_date) c5
          from benchmark_quotes where code = '000852'
        )
        select g.d, g.loss_n, (b.c1 / b.close - 1) * 100 r1, (b.c5 / b.close - 1) * 100 r5
        from g join b on b.d = g.d order by g.d
        """
    )
    rows = cur.fetchall()
    if not rows:
        return {"date": None}
    groups = []
    for key, label, keep in (
        ("0", "一盏亏钱灯都没亮", lambda n: n == 0),
        ("1", "亮了 1 盏", lambda n: n == 1),
        ("2", "亮了 2 盏或更多", lambda n: n >= 2),
    ):
        sel = [r for r in rows if r["loss_n"] is not None and keep(r["loss_n"])]
        item: dict[str, Any] = {"key": key, "label": label}
        for h in ("r1", "r5"):
            v = [float(r[h]) for r in sel if r[h] is not None]
            item[h] = {
                "n": len(v),
                "avg": _num(sum(v) / len(v)) if v else None,
                "up_pct": _num(100 * sum(x > 0 for x in v) / len(v), 0) if v else None,
            }
        groups.append(item)
    last = rows[-1]["loss_n"] or 0
    return {
        "date": rows[-1]["d"],
        "since": rows[0]["d"],
        "days": len(rows),
        "today": str(min(last, 2)),
        "groups": groups,
    }


def _judgements(cur) -> dict:
    """系统自己的判断第二天对不对(题材层面;不含任何个股与收益)。"""
    cur.execute(
        "select count(*) filter (where model_right is not null) judged, count(*) filter (where model_right) model_ok, "
        "count(*) filter (where machine_right) machine_ok, min(judged_on) filter (where model_right is not null) since, "
        "max(judged_on) filter (where model_right is not null) until from ruling_judgement_daily where ruling_kind = 'home'"
    )
    home = cur.fetchone()
    cur.execute(
        "select distinct on (judged_on, object_key) judged_on, object_key, model_value, model_right, "
        "(detail->'d1'->>'excess')::numeric ex from ruling_judgement_daily "
        "where ruling_kind = 'state' and model_right is not null and object_kind in ('reason', 'cluster', 'board') order by judged_on desc, object_key, ruling_id desc limit 6"
    )
    said = {
        "normal": "状态正常",
        "reaccumulate": "重新走强",
        "distribute": "在走弱",
        "pending": "开始分化",
    }
    states = [
        {
            "date": r["judged_on"],
            "theme": str(r["object_key"]).split(":", 1)[-1],
            "said": said.get(r["model_value"], "状态有变"),
            "right": r["model_right"],
            "excess": _num(r["ex"], 1),
        }
        for r in cur.fetchall()
    ]
    return {
        "date": home["until"],
        "since": home["since"],
        "judged": home["judged"],
        "model_ok": home["model_ok"],
        "machine_ok": home["machine_ok"],
        "states": states,
    }


def _default(o):
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    if isinstance(o, Decimal):
        return float(o)
    raise TypeError(type(o).__name__)


def _strings(o: Any) -> list[str]:
    if isinstance(o, str):
        return [o]
    if isinstance(o, dict):
        return [x for v in o.values() for x in _strings(v)]
    if isinstance(o, list):
        return [x for v in o for x in _strings(v)]
    return []


def assert_market_level_only(out: dict[str, Any]) -> None:
    """公开件里任何一段文字带个股代码就整份不写(上一份留在原地)。"""
    hits = [t for t in _strings(out) if _STOCK_CODE.search(t)]
    if hits:
        raise ValueError(f"公开件里出现个股代码,拒绝写出:{len(hits)} 处")


_BLOCKS = (
    ("intraday", _intraday),
    ("lamps", _lamps),
    ("themes", _themes),
    ("seesaw", _seesaw),
    ("after_lamps", _after_lamps),
    ("judgements", _judgements),
)


def build(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    """整份公开读数 · 单块读不到只缺这一块(页面据此不画),不拖垮别的块。"""
    out: dict[str, Any] = {"schema": 1, "generated_at": datetime.now(BJ).strftime("%Y-%m-%d %H:%M")}
    conn.execute("SET TRANSACTION READ ONLY")
    for key, fn in _BLOCKS:
        try:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                out[key] = fn(cur)
        except psycopg.Error as exc:
            out[key] = {"date": None, "error": type(exc).__name__}
    return out


def write_site_extra(out: dict[str, Any], path: Path) -> str:
    """先核后写 · 原子替换(发布机任何时刻读到的都是完整的一份)。"""
    assert_market_level_only(out)
    text = json.dumps(out, ensure_ascii=False, default=_default, separators=(",", ":"))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    return text


def run_export(path: Path | None = None) -> dict[str, Any]:
    with db_session() as conn:
        out = build(conn)
    write_site_extra(out, path or OUT_PATH)
    broken = [k for k, _ in _BLOCKS if "error" in out[k]]
    covers = out["lamps"].get("date")
    note_receipt(rows_written=1, covers_date=covers, degraded=bool(broken), broken=broken)
    return {"covers": str(covers), "broken": broken}


@scheduled_job(trigger="interval", operation="public_site_export", minutes=20)
def job_public_site_export() -> dict[str, Any]:
    """每 20 分钟 · 公开网站取数件(0 LLM · 只读库 · 只写 var/public_site/site_extra.json)。"""
    return run_export()


def main() -> int:
    res = run_export()
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
