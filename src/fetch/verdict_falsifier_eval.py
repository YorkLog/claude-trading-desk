"""候选裁决证伪求值(DEC-262 C1 · 2026-10-02 · 0-LLM · 20:14 与 kill 预核同班 · 红线 8:只判不改判)

## 它治什么

庭对候选票写 observe / reject 时,此前只有散文 `falsification`;没有任何 0-LLM 能判「它错了没」,于是
「观察」永远不被证伪(P0-a:002487 09-28「若 09-30 放量越 45 则属错失」—— 10-01 +7.8% 越线,次夜零字)。
DEC-262 C1 把证伪写成结构(`decisions.verdict_falsifier` · 与 `trade_plans.falsifier` 同形),本模块每晚用
**同一个求值器** `plan_falsifier.judge_falsifier` 判近 N 日的 observe / reject,结果落
`mechanical_precheck_daily(scope='verdict_falsifier')`,命中行由 `pending_rulings.LEDGER_CHECKS['verdict_falsified']`
端进次夜必办队列(庭必须给终态:改判 / 维持并写新读数)。

## 边界(红线 8)

- 只判事实 · 不改判 · 不写 decisions 的裁决列;写的是预核表一行(hit / clear / no_data · 逐条如实)。
- 数据缺位一律 `no_data`(与预案存活核同一取向:举证责任在「明确成立」)。
- 求值窗 = **庭日 +1 天**起到今天(庭日 = `court_day(decision_date)` · 庭看的是庭日那天的数据,那天的收盘不算)。
  🔴 2026-10-03 升级质量复核:此前把 `decision_date`(timestamptz · 庭 01:30 落库)原样当执行日传给
  `load_falsifier_facts` ⇒ price 型 `trade_date BETWEEN '10-08 01:30+08' AND …` 把裁决后**第一个交易日**排除
  (正是 C1 立项原型 002487「10-01 +7.8% 越线」那一天);leader_break / cluster_count 型在 Python 里
  `date < datetime` 直接 TypeError ⇒ 被吞成 `no_data`,三种证伪两种永远判不出。
- 只判**每只票最新**那条庭裁:同码之后若有新的票级裁决(庭 / 两槽 · 不含机械预裁行),旧行退出求值 ——
  否则价线一直停在线上,同一条已被改判 / 维持并换线的旧裁决会每晚重进必办队列。

## 🔴 价格型按扣大盘的超额判(DEC-330 A8 · 2026-11-06用户(略))

观察 / 否的 `price` 型证伪(`close_above` / `close_below`)不再拿原始收盘比价线:庭写的价线先换成**相对庭日收盘的幅度**
(线 ÷ 庭日收盘 − 1),再与「本票自庭日收盘的涨幅 − 基准同期涨幅」比 —— 普涨日整片票一起越线,说的是大盘,不是庭等的事来了。
病例:11-05(上涨占比 87%)近 10 晚的观察 / 否价线原始口径命中 25 条,扣中证1000 后 13 条(庭日以来中证1000 均 +2.69% · 现查)。
基准 = 中证1000(`benchmark_quotes` `EXCESS_BENCH_CODE`):庭候选面多是中小盘(流通几十到两百亿),系统的小盘宽基读数(恐慌格 ·
环境档 · 卡面)都用它;全 A 等权没有现成的日序列。`leader_break` / `cluster_count` 两种本来就是本票 / 本线的读数,不变
(🔴 2026-11-16 R6:`cluster_count` 带方向 —— 上行型 `direction:'up'` = 本线封板 ≥N 家即命中,判法在 `judge_falsifier` 同一处)。
买单的 `trade_plans.falsifier`(DEC-235 · 下注的论点线)照旧按原始收盘判(`plan_falsifier.judge_falsifier`),本模块只管观察 / 否。
数据缺位(基准当日缺 / 庭日收盘缺)一律 `no_data`,不退回原始口径(两种口径混在一张表里分不清)。
"""

from __future__ import annotations

from datetime import date as date_type
from datetime import timedelta
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import court_day, now_cn
from src.db.mechanical_precheck import replace_precheck
from src.db.plan_falsifier import falsifier_brief, judge_falsifier, load_falsifier_facts

logger = get_logger("fetch")

SCOPE = "verdict_falsifier"
CHECK_KIND = "verdict_falsifier"
#: 🔴 DEC-330 A8 · 观察 / 否价格型证伪扣的基准(中证1000 · 判据五件登 seed_constant_registry)
EXCESS_BENCH_CODE = "000852"
EXCESS_BENCH_NAME = "中证1000"
#: 回看多少自然日的 observe / reject 裁决(T≤10 的下注窗 ⇒ 10 个交易日 ≈ 14 自然日 · 再长的 observe 已过期不必追)
LOOKBACK_DAYS = 14
_ROOT = Path(__file__).resolve().parents[2]
_OUTPUTS_DIR = _ROOT / "var" / "outputs"

_SQL_VERDICTS = """
SELECT d.decision_id::text AS decision_id, d.stock_code AS code, d.action_type, d.decision_date,
       d.verdict_falsifier, d.observe_resolver, d.cycle_phase, s.name
  FROM decisions d LEFT JOIN stocks s ON s.code = d.stock_code
 WHERE d.task_id = 'daily_council' AND d.decision_class = 'candidate_verdict' AND d.domain = 'stocks'
   AND d.voided_at IS NULL AND d.verdict_falsifier IS NOT NULL
   AND d.action_type IN ('observe', 'reject')
   AND d.decision_date >= %(lo)s
   -- 只判每只票最新的票级裁决:之后庭 / 两槽对同码又裁过 ⇒ 旧行退出(机械预裁 task_id='court_prerank' 不算)
   AND NOT EXISTS (
       SELECT 1 FROM decisions d2
        WHERE d2.stock_code = d.stock_code AND d2.domain = 'stocks'
          AND d2.decision_class = 'candidate_verdict' AND d2.voided_at IS NULL
          AND d2.task_id IN ('daily_council', 'endgame_plan', 'endgame_plan_am')
          AND d2.created_at > d.created_at
   )
 ORDER BY d.decision_date DESC, d.stock_code
"""


_SQL_STOCK_SERIES = """
SELECT q.trade_date, q.close, q.adj_factor AS af, b.close AS bench
  FROM daily_quotes q
  LEFT JOIN benchmark_quotes b ON b.code = %(bench)s AND b.trade_date = q.trade_date
 WHERE q.code = %(code)s AND q.close IS NOT NULL
   AND q.trade_date BETWEEN %(lo)s AND %(hi)s
 ORDER BY q.trade_date
"""


def load_excess_series(
    conn: Any, *, code: str, court_d: date_type, today: date_type
) -> tuple[
    tuple[date_type, float, float, float | None] | None,
    list[tuple[date_type, float | None, float | None]],
]:
    """A8 的事实(读库):庭日收盘那一行(≤ 庭日的最近交易日 · 日, 原始收盘, 复权价, 基准)+ 庭日后每个交易日 (日, 复权价, 基准)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_STOCK_SERIES,
            {
                "bench": EXCESS_BENCH_CODE,
                "code": code,
                "lo": court_d - timedelta(days=20),
                "hi": today,
            },
        )
        rows = [dict(r) for r in cur.fetchall()]
    before = [r for r in rows if r["trade_date"] <= court_d]
    after = [r for r in rows if r["trade_date"] > court_d]
    base = None
    if before:
        b = before[-1]
        # 合入评审第二轮 M2:复权因子缺 ⇒ 复权价记 0 / None ⇒ judge 判 no_data(0208 迁移:读方遇 NULL 显式处理,不许当 1)
        base = (
            b["trade_date"],
            float(b["close"]),
            float(b["close"]) * float(b["af"]) if b.get("af") is not None else 0.0,
            float(b["bench"]) if b.get("bench") is not None else None,
        )
    series = [
        (
            r["trade_date"],
            float(r["close"]) * float(r["af"]) if r.get("af") is not None else None,
            float(r["bench"]) if r.get("bench") is not None else None,
        )
        for r in after
    ]
    return base, series


# rule:court.falsified_digest
def judge_price_excess(
    f: dict[str, Any],
    base: tuple[date_type, float, float, float | None] | None,
    series: list[tuple[date_type, float | None, float | None]],
) -> tuple[str, str, date_type | None]:
    """DEC-330 A8(纯函数):观察 / 否的价格型证伪按扣基准的超额判 → (hit / clear / no_data / not_yet, 说明, 数据日).

    证伪线幅度 = 线 ÷ 庭日原始收盘 − 1;每日超额 = 本票复权价 ÷ 庭日复权价 − 1 −(基准 ÷ 庭日基准 − 1);
    `close_above` ⇔ 超额 > 线幅度 · `close_below` ⇔ 超额 < 线幅度(等于不算 · 与原口径同);连续 N 日 = 最后 N 个交易日都成立。
    """
    if not series:
        return "not_yet", "庭日后尚无收盘", None
    d = series[-1][0]
    _bd, base_raw, base_adj, _bench0 = base if base is not None else (d, 0.0, 0.0, None)
    if _bench0 is None or not base_raw or not base_adj:
        return "no_data", f"庭日收盘或 {EXCESS_BENCH_NAME} 庭日收盘缺 ⇒ 超额判不出 · 只标不撤", d
    base_bench: float = _bench0
    op = str(f.get("op"))
    value = float(f.get("value") or 0.0)
    need = int(f.get("consecutive_days") or 1)
    thr = value / base_raw - 1.0
    tail = series[-need:]
    if len(tail) < need:
        return "clear", f"需连续 {need} 日,庭日后仅 {len(tail)} 个收盘 · 未命中(继续核)", d
    ex: list[tuple[date_type, float, float, float]] = []
    for dd, px, bv in tail:
        if bv is None:
            return "no_data", f"{EXCESS_BENCH_NAME} 有交易日缺行 ⇒ 超额判不出 · 只标不撤", d
        if px is None:
            return "no_data", f"{dd.isoformat()[5:]} 复权因子缺 ⇒ 超额判不出 · 只标不撤", d
        own, bench = px / base_adj - 1.0, bv / base_bench - 1.0
        ex.append((dd, own - bench, own, bench))
    cond = (lambda x: x > thr) if op == "close_above" else (lambda x: x < thr)
    last = ex[-1]
    txt = (
        f"超额口径(扣{EXCESS_BENCH_NAME}):{last[0].isoformat()[5:]} 本票 {last[2] * 100:+.2f}% − {EXCESS_BENCH_NAME} {last[3] * 100:+.2f}% "
        f"= 超额 {last[1] * 100:+.2f}% vs 证伪线 {thr * 100:+.2f}%(= {value:g} ÷ 庭日收盘 {base_raw:g} − 1)"
    )
    if all(cond(x[1]) for x in ex):
        return (
            "hit",
            f"{txt} · 连续 {need} 日{'站上' if op == 'close_above' else '跌破'} · 证伪命中",
            d,
        )
    return "clear", f"{txt} · 需连续 {need} 日 · 未命中", d


def evaluate_verdicts(conn: Any, d: date_type) -> list[dict[str, Any]]:
    """近 LOOKBACK_DAYS 日全部带证伪的 observe / reject ⇒ 预核行(纯读 + 求值 · 不写)."""
    with conn.cursor(row_factory=dict_row) as cur:
        # 🔴 2026-10-09(长假普查 A6):本意「10 个交易日」(T≤10 下注窗)· 原 14 自然日在国庆后只盖约 6 个交易日
        #    ⇒ 观察类裁决提前退出证伪求值 · 改 `lookback_floor`(14 自然日与 10 交易日取更早)
        from src.calendar.trade_calendar import lookback_floor

        cur.execute(_SQL_VERDICTS, {"lo": lookback_floor(d, LOOKBACK_DAYS)})
        rows = [dict(r) for r in cur.fetchall()]
    out: list[dict[str, Any]] = []
    for r in rows:
        f = r.get("verdict_falsifier") or {}
        if not isinstance(f, dict) or not f.get("kind"):
            continue
        # 庭日 = court_day(落库时刻)· 求值从庭日 +1 天起(timestamptz 原样传会排除首个交易日 · 见模块 docstring)
        cday = court_day(r["decision_date"]) if r.get("decision_date") else None
        try:
            if cday is None:
                raise ValueError("decision_date 缺")
            if str(f.get("kind")) == "price":
                # 🔴 DEC-330 A8:观察 / 否的价格线按扣中证1000 的超额判(普涨日不再批量触发)· rule:court.falsified_digest
                base, series = load_excess_series(conn, code=str(r["code"]), court_d=cday, today=d)
                verdict, detail_txt, data_date = judge_price_excess(f, base, series)
            else:
                facts = load_falsifier_facts(
                    conn,
                    code=str(r["code"]),
                    falsifier=f,
                    plan_trade_date=cday + timedelta(days=1),
                    today=d,
                )
                v = judge_falsifier(f, facts)
                verdict, detail_txt, data_date = v.action, v.detail, v.data_date
        except Exception as e:  # noqa: BLE001 · 单条读失败 ⇒ no_data(只标不裁)
            verdict, detail_txt, data_date = (
                "no_data",
                f"证伪事实读取失败 {type(e).__name__}: {str(e)[:120]}",
                None,
            )
        if verdict == "not_yet":
            verdict, detail_txt = "no_data", f"{detail_txt} · 庭日后尚无收盘"
        out.append(
            {
                "code": str(r["code"]),
                "check_kind": CHECK_KIND,
                "item_key": str(r["decision_id"])[:8],
                "verdict": verdict if verdict in ("hit", "clear", "no_data") else "no_data",
                "detail": {
                    "decision_id": r["decision_id"],
                    "action": r["action_type"],
                    "court_day": cday.isoformat() if cday else None,
                    "cycle_phase": r.get("cycle_phase"),
                    "name": r.get("name"),
                    "falsifier": f,
                    "resolver": r.get("observe_resolver"),
                    "judge": detail_txt,
                    "data_date": data_date.isoformat() if data_date else None,
                },
            }
        )
    return out


def render_md(d: date_type, rows: list[dict[str, Any]]) -> str:
    icon = {"hit": "🔴", "clear": "✅", "no_data": "⚪"}
    lines = [
        f"# 候选裁决证伪求值 · {d.isoformat()}(20:14 · 0-LLM · verdict_falsifier_eval · DEC-262 C1)",
        "",
        "> 权威数据在 PG `mechanical_precheck_daily(scope='verdict_falsifier')`;🔴 命中行进次夜必办队列 `verdict_falsified`(庭必须给终态:改判 / 维持并写新读数)。",
        f"> 🔴 价格型证伪按**超额口径**判(DEC-330 A8):本票自庭日收盘的涨幅 − {EXCESS_BENCH_NAME}同期涨幅,与证伪线相对庭日收盘的幅度比;leader_break / cluster_count 不变。",
        f"> 近 {LOOKBACK_DAYS} 日带结构化证伪的 observe / reject 共 **{len(rows)}** 条 · 命中 {sum(1 for r in rows if r['verdict'] == 'hit')} · 未命中 {sum(1 for r in rows if r['verdict'] == 'clear')} · 无数据 {sum(1 for r in rows if r['verdict'] == 'no_data')}",
        "",
    ]
    for r in sorted(rows, key=lambda x: (x["verdict"] != "hit", x["code"])):
        det = r["detail"]
        f = det.get("falsifier") or {}
        lines.append(
            f"- {icon[r['verdict']]} {r['code']} {det.get('name') or ''} · 庭日 {det.get('court_day')} · {det.get('action')} · "
            f"证伪 `{falsifier_brief(f) or f.get('kind')}` · "
            f"{det.get('judge')} · 解判读数:{(det.get('resolver') or '—')[:80]}"
        )
    if not rows:
        lines.append(
            "(近窗无带证伪的 observe / reject —— 20d' 闸上线前的旧行没有结构化子句,属正常)"
        )
    lines.append("")
    lines.append(f"_generated_at={now_cn().isoformat()}_")
    return "\n".join(lines)


def run_verdict_falsifier_eval(conn: Any, d: date_type) -> dict[str, Any]:
    """求值 + 落预核表(整批替换 · 幂等)+ 庭读物 md · 返回如实计数(0 条也报)."""
    try:
        rows = evaluate_verdicts(conn, d)
    except Exception as e:  # noqa: BLE001 · 本段失败不拖垮 kill 预核
        logger.error(f"[verdict_falsifier_eval] 求值失败 · {type(e).__name__}: {e}")
        return {"status": "error", "reason": f"{type(e).__name__}: {str(e)[:160]}"}
    replace_precheck(conn, trade_date=d, scope=SCOPE, rows=rows)
    _OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    out = _OUTPUTS_DIR / f"verdict_falsifier-{d.strftime('%Y%m%d')}.md"
    out.write_text(render_md(d, rows), encoding="utf-8")
    n_hit = sum(1 for r in rows if r["verdict"] == "hit")
    logger.info(
        f"[verdict_falsifier_eval] {d} · 带证伪的 observe/reject {len(rows)} · 命中 {n_hit} → {out.name}"
    )
    return {"status": "ok", "rows": len(rows), "hits": n_hit, "file": str(out)}


__all__ = [
    "CHECK_KIND",
    "EXCESS_BENCH_CODE",
    "judge_price_excess",
    "load_excess_series",
    "LOOKBACK_DAYS",
    "SCOPE",
    "evaluate_verdicts",
    "render_md",
    "run_verdict_falsifier_eval",
]
