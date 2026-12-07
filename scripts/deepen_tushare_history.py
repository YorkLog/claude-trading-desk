"""tushare 历史补深(DEC-321 · 2026-10-31 · W3 项 7)· 零 iFinD 配额 · 限频 · 断点续传 · 幂等 · 默认 dry-run

## 为什么补深、补什么

数据完整性审计 T3 / T4:已接表历史只有 198 日(2026-01-05 起),而 tushare 接口可回溯 2015~2019;「五年估值分位给不了」「`report_rc` 10 次/天」
是**回补边界被读成能力边界**(08-11 的回补深度前提——账号档位——已变)。本脚本把存量表往前补,**只让分位 / 复算的样本变大**。

🔴 **不拿补深后的历史直接改任何阈值或规则**(用户 10-31:(略)):规则改动要用户拍板,
补深只是数据到位。每份数据的「它回答什么 · 接到哪 · 谁读」见 `TASKS[*]['why'|'reader']`(`--list` 打印)—— **暂无读方的如实写「暂无读方」**。

## 任务清单(`--task` 可重复 · `--list` 看全)

| task | tushare 接口 | 目标表 | 缺省起点 | 行标 / 口径 |
|---|---|---|---|---|
| `daily_quotes` | `daily` + `daily_basic` + `adj_factor` | `daily_quotes` | 2019-01-02 | `source_vendor='tushare'` · `mcap_yi` / `total_shares` / `pb` / `pe_ttm` 同日 tushare;**`pe_static`(市盈率-动态)补深段为空**(tushare 无此量 · 财报库 2023Q1 起);因子 = tushare 官方(与全史回写同基数)|
| `daily_basic` | `daily_basic` | `daily_basic_daily` | 2019-01-02 | `source_vendor='tushare'` · 只写认证列(`emergency.columns` · 含 DEC-321 加的 free_share / turnover_rate_f);**亏损股 `pe_ttm` / `pb` tushare 为空(iFinD 存负)⇒ 补深段与 2024-01 起的 iFinD / local 段口径不同,按 `source_vendor` 分段读** |
| `moneyflow_l2` | `moneyflow` | `moneyflow_l2_daily` | 2019-01-02 | tushare 自有表 |
| `tdx_stock_daily` | `bak_daily` | `tdx_stock_daily` | 2019-01-02 | tushare 自有表 · `placeholder_guard` 生效(占位日丢弃) |
| `tech_factor` | `stk_factor_pro` | `tech_factor_daily` | 2019-01-02 | tushare 自有表 |
| `chip_cost` | `cyq_perf` | `chip_cost_tushare_daily` | 2019-01-02 | tushare 自有表(筹码模型 · 与 iFinD 问财筹码不是同一模型) |
| `capital_flow_dc` | `moneyflow_dc` | `capital_flow_dc_daily` | 2023-09-01 | 东财口径 · tushare 自有表(接口起点 2023-09)|
| `limit_list_ths` | `limit_list_ths` | `limit_list_ths_daily` | 2023-12-01 | tushare 自有表(只核对不替换 · 接口起点 2023-12)|
| `report_rc` | `report_rc` | `consensus_report_rc` | 2022-08-01 | 4 年 · 分片 7 天(`consensus_rc.backfill_range` · 滑动窗限速)|

**`--end` 缺省 = 目标表现存最早日前一天** —— 补深永远不与现存行重叠(iFinD / local 段一行不动);明确给 `--end` 才越过。

## 用法

    uv run python scripts/deepen_tushare_history.py --list
    uv run python scripts/deepen_tushare_history.py --task tdx_stock_daily                  # dry-run:区间 / 天数 / 预计调用数 / 预计耗时,不写
    uv run python scripts/deepen_tushare_history.py --task tdx_stock_daily --apply [--max-days 200]
    --start 2019-01-02 --end 2026-01-04 --rpm 55 --state-dir var/state
断点:`--state-dir/deepen_<task>.json` 记已完成日;中断后原命令重跑即续(另有「库里该日已有 ≥ 90% 行」兜底判据 · 状态文件丢了也不重拉)。
退出码:0 完成 · 1 有日期失败 · 2 参数错。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from psycopg.rows import dict_row  # noqa: E402

from src.core.logging import get_logger  # noqa: E402
from src.db.pool import db_session  # noqa: E402

logger = get_logger("fetch")

DEFAULT_STATE_DIR = ROOT / "var" / "state"
#: 库里该日已有 ≥ 这个比例的「同表近期常态日行数」⇒ 视为已补(状态文件丢失时的兜底)
ALREADY_DONE_RATIO = 0.9
#: 最早处连续这么多个交易日全空 ⇒ 判到接口起点 · 停
EMPTY_STREAK_STOP = 20

TASKS: dict[str, dict[str, Any]] = {
    "daily_quotes": {
        "kind": "daily_quotes",
        "table": "daily_quotes",
        "start": "2019-01-02",
        "calls_per_day": 5,  # daily 1~2 + daily_basic 1~2 + adj_factor 2(分页)
        "why": "收盘价 / 成交 / 市值 / 复权因子的长史:五年估值分位、长窗口位阶、复权收益都需要 2024-01 之前的样本",
        "reader": "`daily_quotes_qfq` 视图 · `query_daily_quotes` · 各价格位阶 / 均线 / 分位类读数(读窗长度由读方自定 · 补深只让可用样本变长)· 不改任何阈值",
    },
    "daily_basic": {
        "kind": "daily_basic",
        "table": "daily_basic_daily",
        "start": "2019-01-02",
        "calls_per_day": 2,
        "why": "估值 / 换手 / 股本的长史:五年估值分位(`query_intraday.py` 原写「给不了」是回补边界不是能力边界)",
        "reader": "`query_daily_basic` · `src/db/valuation_pg.py` 分位读口 · 有效换手 60 日分位(game_state)· 补深段 `source_vendor='tushare'`(亏损股 pe_ttm / pb 为空 · 与 2024-01 起 iFinD / local 段口径不同 ⇒ 读方按 source_vendor 分段)· 不改阈值",
    },
    "moneyflow_l2": {
        "kind": "yaml",
        "table": "moneyflow_l2_daily",
        "yaml": "moneyflow_l2_daily",
        "start": "2019-01-02",
        "calls_per_day": 2,
        "why": "L2 四档毛额(超大 / 大 / 中 / 小单买卖):资金流向的长史,让「主力净流入」类读数的分位样本变长",
        "reader": "证据包 L2 资金段 · `query_individual_capital_flow`(tushare 口径只作独立读数 · 不与 iFinD 主力净额混读)· 补深后读窗长度由读方自定",
    },
    "tdx_stock_daily": {
        "kind": "yaml",
        "table": "tdx_stock_daily",
        "yaml": "tdx_stock_daily",
        "start": "2019-01-02",
        "calls_per_day": 2,
        "why": "通达信个股日指标(内外盘 / 攻击波 / 强度):T+1 接力与 D0 拥挤读数的长史",
        "reader": "证据包通达信段 · `query_tdx_board` 个股侧(现读 2026-01-05 起 198 日)· 补深只加长样本",
    },
    "tech_factor": {
        "kind": "yaml",
        "table": "tech_factor_daily",
        "yaml": "tech_factor_daily",
        "start": "2019-01-02",
        "calls_per_day": 1,
        "why": "技术因子(RSI / MTM / BRAR / KDJ / MACD 等 40 列)长史:追高读数的百分位尺(`rsi24_pr` 等)样本变长",
        "reader": "`tech_chase`(追高读数)· `tushare_dimensions` 校准段 · 只印读数不进闸(DEC-248)· 补深只让分位样本变大",
    },
    "chip_cost": {
        "kind": "yaml",
        "table": "chip_cost_tushare_daily",
        "yaml": "chip_cost_tushare_daily",
        "start": "2019-01-02",
        "calls_per_day": 2,
        "why": "筹码成本分位(5 / 15 / 50 / 85 / 95%)与胜率长史:获利盘 / 套牢盘的历史位置",
        "reader": "`query_chip_distribution` · 强手成本 / 筹码均价(game_state · **注意:筹码均价 ≠ 真强手成本 · DEC-322 已拆开**)· 补深不改强手成本口径",
    },
    "capital_flow_dc": {
        "kind": "yaml",
        "table": "capital_flow_dc_daily",
        "yaml": "capital_flow_dc_daily",
        "start": "2023-09-01",
        "calls_per_day": 2,
        "why": "东财口径个股主力资金流长史(接口起点 2023-09):与 iFinD 主力净额并排的第二个量",
        "reader": "证据包东财独立量段 · `two_source_parity` 对账 · 个股读数里东财口径只作并排,不与 iFinD 混成一条序列",
    },
    "limit_list_ths": {
        "kind": "yaml",
        "table": "limit_list_ths_daily",
        "yaml": "limit_list_ths_daily",
        "start": "2023-12-01",
        "calls_per_day": 1,
        "why": "同花顺涨停榜(连板数 / 开板次数 / 涨停原因)长史:与涨停池读数的核对面",
        "reader": "只核对不替换(涨停原因线读数仍以现行池为准)· 暂无新增读方 · 补深只落库",
    },
    "report_rc": {
        "kind": "report_rc",
        "table": "consensus_report_rc",
        "start": "2022-08-01",
        "calls_per_day": 0,
        "why": "券商盈利预测明细 4 年:一致预期的修订历史、卖方覆盖阶段 / 停更率的分母样本",
        "reader": "`query_consensus_revision` · 卖方覆盖阶段(`sellside_stage`)· 补深只让叙事温度计的历史样本变大;**不进任何闸**(DEC-263 E2 证伪「上修 = 早期信号」)",
    },
}


# ── 通用 ────────────────────────────────────────────────────────────────


def _pro() -> Any:
    from src.fetch.tushare_supplement import _ensure_pro

    return _ensure_pro()


def trade_days(start: dt.date, end: dt.date) -> list[dt.date]:
    """tushare `trade_cal`(上交所 · 开市日)· 1 次调用 · 升序(本地日历只盖近三年,补深要 2019 起)."""
    df = _pro().trade_cal(
        exchange="SSE",
        start_date=start.strftime("%Y%m%d"),
        end_date=end.strftime("%Y%m%d"),
        is_open=1,
    )
    out = sorted(
        dt.date(int(str(x)[:4]), int(str(x)[4:6]), int(str(x)[6:8]))
        for x in df["cal_date"].tolist()
    )
    return out


def earliest_in_table(table: str) -> dt.date | None:
    col = "report_date" if table == "consensus_report_rc" else "trade_date"
    with db_session() as conn:
        r = conn.execute(f"SELECT min({col}) AS d FROM {table}").fetchone()  # noqa: S608 · 常量表名
    return r["d"] if r and r["d"] else None


def rows_by_day(table: str, start: dt.date, end: dt.date) -> dict[dt.date, int]:
    with db_session() as conn:
        rs = conn.execute(
            f"SELECT trade_date, count(*) AS n FROM {table} WHERE trade_date BETWEEN %s AND %s GROUP BY 1",  # noqa: S608
            (start, end),
        ).fetchall()
    return {r["trade_date"]: int(r["n"]) for r in rs}


def typical_day_rows(table: str) -> int:
    """目标表近 60 个有行日的行数中位数(「已补」兜底判据的分母)· 空表返 0."""
    with db_session() as conn:
        rs = conn.execute(
            f"SELECT count(*) AS n FROM {table} GROUP BY trade_date ORDER BY trade_date DESC LIMIT 60"  # noqa: S608
        ).fetchall()
    ns = sorted(int(r["n"]) for r in rs)
    return ns[len(ns) // 2] if ns else 0


class State:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.done: set[str] = set()
        if path.exists():
            self.done = set(json.loads(path.read_text(encoding="utf-8")).get("done", []))

    def mark(self, d: dt.date) -> None:
        self.done.add(d.isoformat())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"done": sorted(self.done)}), encoding="utf-8")
        tmp.replace(self.path)


def plan_days(
    task: str, start: dt.date, end: dt.date, state: State
) -> tuple[list[dt.date], dict[str, Any]]:
    """要处理的日子(最近优先 · 从近往远)+ 计划读数 · 已在状态文件 / 库里已有 ≥ 90% 常态行数的日子跳过."""
    spec = TASKS[task]
    days = trade_days(start, end)
    have: dict[dt.date, int] = {}
    typical = 0
    if spec["kind"] != "report_rc":
        have = rows_by_day(spec["table"], start, end)
        typical = typical_day_rows(spec["table"])
    todo = [
        d
        for d in reversed(days)
        if d.isoformat() not in state.done
        and not (typical and have.get(d, 0) >= typical * ALREADY_DONE_RATIO)
    ]
    return todo, {
        "calendar_days": len(days),
        "todo_days": len(todo),
        "already_in_table": sum(1 for d in days if have.get(d, 0) > 0),
        "est_calls": len(todo) * int(spec.get("calls_per_day", 0)),
    }


# ── 各类任务 ────────────────────────────────────────────────────────────


def run_yaml_day(task: str, d: dt.date) -> dict[str, Any]:
    """tushare 自有表:走现行 yaml 映射(`supplement_table` · 单位换算 / 列映射 / placeholder_guard 同日更)· 补深时 lookback 固定 1."""
    from src.fetch import tushare_supplement as ts

    cfg = (ts._load_config().get("tables") or {}).get(TASKS[task]["yaml"]) or {}
    cfg["lookback_days"] = 1  # 补深逐日调用 · 不要每次再回看 N 天(进程内改缓存配置 · 不写文件)
    return ts.supplement_table(TASKS[task]["yaml"], target_date=d)


def run_daily_basic_day(d: dt.date) -> dict[str, Any]:
    from src.core import data_dictionary as dd
    from src.fetch import tushare_supplement as ts

    cols = dd.emergency_columns("daily_basic_daily")
    return ts.supplement_table("daily_basic_daily", target_date=d, only_columns=cols)


_SQL_DEEP_QUOTE = """
INSERT INTO daily_quotes (code, trade_date, open, high, low, close, volume, amount,
                          mcap_yi, total_shares, pb, pe_ttm, adj_factor, source_vendor)
VALUES (%(code)s, %(d)s, %(open)s, %(high)s, %(low)s, %(close)s, %(volume)s, %(amount)s,
        %(mcap_yi)s, %(total_shares)s, %(pb)s, %(pe_ttm)s, %(adj_factor)s, 'tushare')
ON CONFLICT (code, trade_date) DO NOTHING
"""


def _names_all() -> dict[str, str]:
    """stock_basic 在市 + 退市 + 暂停上市(补深要写历史上存在过的码 · FK stocks)· 3 次调用."""
    from src.fetch.tushare_backup import code6

    out: dict[str, str] = {}
    pro = _pro()
    for status in ("L", "D", "P"):
        df = pro.stock_basic(list_status=status, fields="ts_code,name")
        for r in df.to_dict("records") if df is not None and len(df) else []:
            c = code6(r.get("ts_code"))
            if c:
                out[c] = str(r.get("name") or "").strip()
    return out


def run_daily_quotes_day(d: dt.date, names: dict[str, str]) -> dict[str, Any]:
    """一个历史交易日的收盘行:daily + daily_basic + adj_factor 三接口合成 · 只补缺行(ON CONFLICT DO NOTHING)."""
    from src.fetch import tushare_eod_fill as ef
    from src.fetch.ifind_eod import ensure_stocks
    from src.fetch.tushare_backup import fetch_daily

    daily = fetch_daily(d)
    if not daily:
        return {"status": "empty", "rows": 0}
    basic = ef.fetch_daily_basic(d)
    af = ef.fetch_adj_factor(d)
    rows = []
    for c, r in daily.items():
        if r.get("close") is None:
            continue
        b = basic.get(c) or {}
        rows.append(
            {
                "code": c,
                "d": d,
                "open": r["open"],
                "high": r["high"],
                "low": r["low"],
                "close": r["close"],
                "volume": r["volume"],
                "amount": r["amount"],
                "mcap_yi": b.get("mcap_yi"),
                "total_shares": b.get("total_shares"),
                "pb": b.get("pb"),
                "pe_ttm": b.get("pe_ttm"),
                "adj_factor": af.get(c),
            }
        )
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT code FROM stocks WHERE code = ANY(%s)", ([r["code"] for r in rows],)
            )
            have = {str(x["code"]) for x in cur.fetchall()}
        new = [r["code"] for r in rows if r["code"] not in have]
        if new:
            ensure_stocks(conn, [(c, names.get(c, c)) for c in new])
        n = 0
        with conn.transaction(), conn.cursor() as cur:
            for r in rows:
                cur.execute(_SQL_DEEP_QUOTE, r)
                n += cur.rowcount
    return {
        "status": "ok",
        "rows": n,
        "fetched": len(rows),
        "af_missing": sum(1 for r in rows if r["adj_factor"] is None),
    }


def run_report_rc(start: dt.date, end: dt.date) -> dict[str, Any]:
    from src.fetch import consensus_rc as rc

    rc.CHUNK_DAYS = 7  # 补深用 7 天片(账号升档后无日额度 · 片越小越不会触 5,000 行疑似上限)
    return rc.backfill_range(start, end, sleep_s=1.0, newest_first=True)


# ── 主流程 ──────────────────────────────────────────────────────────────


def run_task(
    task: str,
    start: dt.date | None,
    end: dt.date | None,
    *,
    apply: bool,
    max_days: int | None,
    state_dir: Path,
) -> dict[str, Any]:
    spec = TASKS[task]
    s = start or dt.date.fromisoformat(spec["start"])
    if end is None:
        first = earliest_in_table(spec["table"])
        e = (first - dt.timedelta(days=1)) if first else dt.date.today()
    else:
        e = end
    out: dict[str, Any] = {
        "task": task,
        "table": spec["table"],
        "range": [s.isoformat(), e.isoformat()],
    }
    if s > e:
        out["note"] = "起点晚于终点(现存最早日已早于缺省起点 · 无需补深)"
        return out
    if spec["kind"] == "report_rc":
        out["plan"] = {
            "chunks_est": ((e - s).days // 7) + 1,
            "est_minutes_at_rpm": "≈ chunks × (1 次调用 + 1 s)",
        }
        if apply:
            out["result"] = run_report_rc(s, e)
        return out
    state = State(state_dir / f"deepen_{task}.json")
    todo, plan = plan_days(task, s, e, state)
    out["plan"] = plan
    if not apply:
        out["dry_run"] = True
        return out
    names = _names_all() if spec["kind"] == "daily_quotes" else {}
    done = fail = empty_streak = rows = 0
    failures: list[str] = []
    t0 = time.time()
    for d in todo[: max_days or None]:
        try:
            if spec["kind"] == "yaml":
                res = run_yaml_day(task, d)
            elif spec["kind"] == "daily_basic":
                res = run_daily_basic_day(d)
            else:
                res = run_daily_quotes_day(d, names)
        except Exception as ex:  # noqa: BLE001 · 单日失败不阻塞(下次重跑续)
            res = {"status": "fail", "reason": f"{type(ex).__name__}: {ex!s:.120}"}
        st = str(res.get("status"))
        if st in ("ok", "partial", "ok_dedup"):
            state.mark(d)
            done += 1
            rows += int(res.get("upserted") or res.get("rows") or 0)
            empty_streak = 0
        elif st in ("empty",) or (st == "fail" and "0 rows" in str(res.get("reason"))):
            empty_streak += 1
            if empty_streak >= EMPTY_STREAK_STOP:
                out["stopped"] = (
                    f"连续 {EMPTY_STREAK_STOP} 个交易日 0 行 ⇒ 判到接口起点(最后一天 {d})"
                )
                break
        else:
            fail += 1
            failures.append(f"{d}:{str(res.get('reason'))[:60]}")
        if (done + fail) % 50 == 0:
            logger.info(
                f"deepen {task} · 进度 done={done} fail={fail} rows={rows} · {time.time() - t0:.0f}s"
            )
    out["result"] = {
        "done_days": done,
        "failed_days": fail,
        "rows": rows,
        "failures": failures[:20],
    }
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="tushare 历史补深(DEC-321 · 零 iFinD · 默认 dry-run)")
    ap.add_argument(
        "--task", action="append", choices=sorted(TASKS), help="可重复;不给 + --list 之外 = 报错"
    )
    ap.add_argument("--list", action="store_true", help="打印全部任务的用途与读方")
    ap.add_argument("--start", type=dt.date.fromisoformat)
    ap.add_argument("--end", type=dt.date.fromisoformat)
    ap.add_argument("--apply", action="store_true", help="真补(默认 dry-run)")
    ap.add_argument("--max-days", type=int, help="本次最多处理几个交易日(分批跑)")
    ap.add_argument("--rpm", type=int, default=55)
    ap.add_argument("--state-dir", type=Path, default=DEFAULT_STATE_DIR)
    a = ap.parse_args(argv)
    if a.list:
        for k, v in TASKS.items():
            print(
                f"{k}: 表 {v['table']} · 缺省起点 {v['start']}\n  回答什么:{v['why']}\n  谁读 / 怎么读:{v['reader']}"
            )
        return 0
    if not a.task:
        ap.error("--task 必给(或 --list)")
    from src.fetch.tushare_throttle import install_global_limit

    install_global_limit(a.rpm)
    rc = 0
    for t in a.task:
        res = run_task(t, a.start, a.end, apply=a.apply, max_days=a.max_days, state_dir=a.state_dir)
        print(json.dumps(res, ensure_ascii=False, default=str))
        if (res.get("result") or {}).get("failed_days"):
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
