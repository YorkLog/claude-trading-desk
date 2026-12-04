"""研究预判机器账 · 每日 19 ~ 22 点每小时 · 收研究层可结算的判断 + 按复权收盘结算 T+1 / T+w(0-LLM · 只是量尺).

⚠️ 2026-10-18 · `docs/audits/DESIGN-2026-10-18-research-to-trade.md` §6 C · 迁移 0310 · 不改任何权重(DEC-226)

## 为什么

「研究层有没有辅助决策」此前答不出数据:周会方向预判记分卡每周从散文里逐晚判赢 / 输、不累计;ICR 上周 5 条预判
0 对 5 错只躺在一份 HTML 里;每晚分链「预判核对」也是散文。本 job 让这件事变成一个每天自己会长的数。

## 收什么(幂等 · 每天回看 `INGEST_LOOKBACK_DAYS` 个日历日 · 唯一键防重)

| kind | 来源 | 篮子 | 对照 |
|---|---|---|---|
| `strongest_pick` | 研判场终稿 `STRONGEST_PICK:` 行(🔴 DEC-330 B1 · `tag` = 类:`main` 主攻线 · `line` 线席 · `research` 研究方向席) | 那一只 | 研究方向席:同链 key_stocks 其余成员等权(没有 ⇒ 全 A 中位)· 线级(`main` / `line`):全 A 中位 |
| 🪦 `main_line` | ~~作战计划 `lines[]`(= 研判场明日主攻 · 庭授权)~~ W8 起不再收(作战计划停收 `lines` · 线的预判与结算由夜里结算 `night_settlement` 承担)· 历史行照结算照念 | 该线清单票 ∪ 梯队 | 全 A 中位 |
| `predict` | 研判场终稿 / 分链文件 + ICR 终稿的 `PREDICT:` 行 | 行里的码 | up / down 看绝对 · beat 看指定篮子或全 A 中位 |
| 🪦 `court_bet` | ~~庭当晚 buy / conditional_buy 裁决~~ W8 起不再收(庭不再对候选裁买 · DEC-338)· 历史行照结算照念 | 那一只 | 全 A 中位 · `tag` 分「挂研究链 / 不挂」 |

## 结算口径

入场 = `call_date` 当日或之前最近一个完整交易日收盘 · 复权收盘 = `close × adj_factor` · T+1 / T+w = 入场后第 1 / 第 w 个
完整交易日(当日行数 ≥ `FULL_DAY_MIN_ROWS`)· 篮子 = 成员等权(缺价不计)· verdict 在 T+w:up = 收益 > 0 · down = < 0 ·
beat = > 对照 · 窗口后再过 `VOID_AFTER_EXTRA_TD` 个交易日仍结算不了 ⇒ void。
"""

from __future__ import annotations

import statistics
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 默认结算窗口(交易日)· 研究层判断的兑现尺度对齐下注窗口里「持有以天计」的中段(T+1 另存 · 两个都念)
WINDOW_TD = 5
#: 收件回看的日历日数(长假 + 周末 + 一晚没开链也够;唯一键防重,重扫无副作用)
INGEST_LOOKBACK_DAYS = 12
#: 一个交易日算「完整」的最少行数(全 A 约 5,500 只 · 低于此 = 当日行情还没收齐,不拿来结算)
FULL_DAY_MIN_ROWS = 4000
#: 窗口后再等这么多个交易日仍无价 ⇒ void(停牌 / 退市)
VOID_AFTER_EXTRA_TD = 10
#: 读数回看(记分卡默认窗口 · 日历日)
SCORE_LOOKBACK_DAYS = 60
#: 研判场 · ICR 任务名(终稿文件名前缀)
MAINLINE_TASK = "mainline_review"
ICR_TASK = "industry_chain_research"
CALL_KINDS = ("strongest_pick", "main_line", "predict", "court_bet")

_ROOT = Path(__file__).resolve().parents[2]
_OUTPUTS = _ROOT / "var" / "cowork_outputs"

_INSERT = (
    "INSERT INTO research_call_ledger (call_date, kind, source_task, subject, tag, codes, direction, bench_kind, "
    "bench_codes, window_td, basis, source_ref) VALUES (%(call_date)s, %(kind)s, %(source_task)s, %(subject)s, %(tag)s, "
    "%(codes)s, %(direction)s, %(bench_kind)s, %(bench_codes)s, %(window_td)s, %(basis)s, %(source_ref)s) "
    "ON CONFLICT ON CONSTRAINT uq_research_call DO NOTHING"
)


# ════════════════════════════════════════════════════════════════
# 收件
# ════════════════════════════════════════════════════════════════


def _row(
    call_date: date,
    kind: str,
    source_task: str,
    subject: str,
    codes: list[str],
    *,
    direction: str = "beat",
    bench_kind: str = "all_a",
    bench_codes: list[str] | None = None,
    window_td: int = WINDOW_TD,
    basis: str = "",
    source_ref: str = "",
    tag: str | None = None,
) -> dict[str, Any]:
    return {
        "call_date": call_date,
        "kind": kind,
        "source_task": source_task,
        "subject": subject[:200],
        "tag": tag,
        "codes": sorted(set(codes)),
        "direction": direction,
        "bench_kind": bench_kind,
        "bench_codes": sorted(set(bench_codes)) if bench_codes else None,
        "window_td": int(window_td),
        "basis": (basis or "")[:300] or None,
        "source_ref": source_ref or None,
    }


def _key_stock_codes(conn: Any, direction_key: str) -> list[str]:
    from src.db.research_view import _as_list

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT key_stocks FROM active_directions WHERE direction_key = %s", (direction_key,)
        )
        r = cur.fetchone()
    return [
        str(k.get("code"))
        for k in _as_list((r or {}).get("key_stocks"))
        if isinstance(k, dict) and k.get("code")
    ]


def _seat_texts(court_day: date, root: Path | None = None) -> list[tuple[str, str]]:
    base = (root or _OUTPUTS) / "_work"
    out: list[tuple[str, str]] = []
    for p in sorted(base.glob(f"{MAINLINE_TASK}-{court_day:%Y%m%d}-*.md")):
        if p.name.endswith("-ckpt.md"):
            continue
        try:
            out.append(
                (
                    p.relative_to(_ROOT).as_posix() if p.is_relative_to(_ROOT) else p.as_posix(),
                    p.read_text(encoding="utf-8", errors="replace"),
                )
            )
        except OSError as e:
            logger.warning(f"research_call_ledger · 读分链失败 {p.name} · {type(e).__name__}: {e}")
    return out


# rule:mainline.strongest_pick_kinds
def calls_from_mainline(
    conn: Any, court_day: date, *, final_md: str | None = None, root: Path | None = None
) -> list[dict[str, Any]]:
    """研判场当晚:终稿 `STRONGEST_PICK:` + 终稿与分链文件的 `PREDICT:` 行.

    🔴 DEC-330 B1(2026-11-06):最强票按类入账(`tag` = `main` / `line` / `research`)—— 研究方向席的照对同链结算
    (「照结算」· 同一只票也是线级最强票时两行都收),线级两类对全 A 中位(线没有 key_stocks 同伴)。
    """
    from src.feishu.headline import PICK_KIND_RESEARCH, parse_predicts, parse_strongest_pick_rows

    if final_md is None:
        from src.fetch.desk_face_cards import read_final

        final_md = read_final(MAINLINE_TASK, f"{court_day:%Y%m%d}", root=root)
    rows: list[dict[str, Any]] = []
    ref = f"{MAINLINE_TASK}-{court_day:%Y%m%d}-final.md"
    for p in parse_strongest_pick_rows(final_md or ""):
        research = p["pick_kind"] == PICK_KIND_RESEARCH
        peers = (
            [c for c in _key_stock_codes(conn, p["direction_key"]) if c != p["code"]]
            if research
            else []
        )
        rows.append(
            _row(
                court_day,
                "strongest_pick",
                MAINLINE_TASK,
                p["direction_key"],
                [p["code"]],
                bench_kind="peers" if peers else "all_a",
                bench_codes=peers or None,
                basis=p["basis"],
                source_ref=ref,
                tag=p["pick_kind"],
            )
        )
    texts = [(ref, final_md or ""), *_seat_texts(court_day, root)]
    for src_ref, md in texts:
        for pr in parse_predicts(md):
            rows.append(
                _row(
                    court_day,
                    "predict",
                    MAINLINE_TASK,
                    pr["subject"],
                    pr["codes"],
                    direction=pr["direction"],
                    bench_kind="basket" if pr["bench_codes"] else "all_a",
                    bench_codes=pr["bench_codes"],
                    window_td=pr["window_td"],
                    basis=pr["basis"],
                    source_ref=src_ref,
                )
            )
    return rows


def calls_from_icr(
    call_date: date, *, md: str | None = None, root: Path | None = None
) -> list[dict[str, Any]]:
    """周日 ICR 终稿的 `PREDICT:` 行(上周 5 条 0 对 5 错那一类 · 从此进累计分母)."""
    from src.feishu.headline import parse_predicts

    if md is None:
        from src.fetch.desk_face_cards import read_final

        md = read_final(ICR_TASK, f"{call_date:%Y%m%d}", root=root)
    ref = f"{ICR_TASK}-{call_date:%Y%m%d}-final.md"
    return [
        _row(
            call_date,
            "predict",
            ICR_TASK,
            pr["subject"],
            pr["codes"],
            direction=pr["direction"],
            bench_kind="basket" if pr["bench_codes"] else "all_a",
            bench_codes=pr["bench_codes"],
            window_td=pr["window_td"],
            basis=pr["basis"],
            source_ref=ref,
        )
        for pr in parse_predicts(md or "")
    ]


#: 🪦 W8 第 8 组(DEC-338 · 2026-11-23):「把夜里名单收成预判」的两个来源退 —— `calls_from_battle_plan`(作战计划主攻线 · 线篮子 =
#:    清单 ∪ 梯队)与 `calls_from_court`(庭当晚买入类裁决):作战计划停收 `lines` / `items`、庭不再对候选裁买,这两路的人群不存在;
#:    线的预判与结算由夜里结算(`night_settlement.settle` · `card_judgement.settlement`)承担。`main_line` / `court_bet` 的历史行照结算、记分卡照念
#:    (`CALL_KINDS` 与迁移 0310 的 CHECK 是同一份 · 不动)。
RETIRED_SOURCES: tuple[str, ...] = ("battle_plan", "court")


def ingest(conn: Any, today: date, *, root: Path | None = None) -> dict[str, int]:
    """回看 `INGEST_LOOKBACK_DAYS` 个日历日收件(幂等)· 每个来源单独保存点,一处读坏不毁其余."""
    got: dict[str, int] = dict.fromkeys(CALL_KINDS, 0)
    for back in range(INGEST_LOOKBACK_DAYS + 1):
        d = today - timedelta(days=back)
        for label, fn in (
            ("mainline", lambda d=d: calls_from_mainline(conn, d, root=root)),
            ("icr", lambda d=d: calls_from_icr(d, root=root)),
        ):
            try:
                with conn.transaction():
                    rows = fn()
                    with conn.cursor() as cur:
                        for r in rows:
                            cur.execute(_INSERT, r)
                            if cur.rowcount:
                                got[r["kind"]] += 1
            except Exception as e:  # noqa: BLE001 · 一个来源读坏只少这一份
                logger.warning(
                    f"research_call_ledger · 收件 {label} {d} 失败 · {type(e).__name__}: {e!s:.160}"
                )
    return got


# ════════════════════════════════════════════════════════════════
# 结算
# ════════════════════════════════════════════════════════════════


def full_days(conn: Any, since: date, *, min_rows: int = FULL_DAY_MIN_ROWS) -> list[date]:
    """`since` 之后(含)全部完整交易日(行数 ≥ `min_rows`)升序."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trade_date FROM daily_quotes WHERE trade_date >= %s GROUP BY trade_date "
            "HAVING count(*) >= %s ORDER BY trade_date",
            (since, min_rows),
        )
        return [r["trade_date"] for r in cur.fetchall()]


def _adj_close(conn: Any, d: date, codes: list[str] | None) -> dict[str, float]:
    with conn.cursor(row_factory=dict_row) as cur:
        if codes is None:
            cur.execute(
                "SELECT code, close * COALESCE(adj_factor, 1) AS px FROM daily_quotes WHERE trade_date = %s AND close > 0",
                (d,),
            )
        else:
            cur.execute(
                "SELECT code, close * COALESCE(adj_factor, 1) AS px FROM daily_quotes "
                "WHERE trade_date = %s AND close > 0 AND code = ANY(%s)",
                (d, codes),
            )
        return {str(r["code"]): float(r["px"]) for r in cur.fetchall() if r["px"]}


def _rets(p0: dict[str, float], p1: dict[str, float], codes: list[str] | None) -> list[float]:
    keys = p0.keys() & p1.keys() if codes is None else [c for c in codes if c in p0 and c in p1]
    return [p1[c] / p0[c] - 1.0 for c in keys if p0[c] > 0]


def _mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


class _PxCache:
    """一次结算里同一天的复权收盘只读一次(全 A 中位每天要 5,500 行)."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn
        self.all: dict[date, dict[str, float]] = {}

    def day(self, d: date) -> dict[str, float]:
        if d not in self.all:
            self.all[d] = _adj_close(self.conn, d, None)
        return self.all[d]


def _leg(
    cache: _PxCache,
    entry: date,
    target: date,
    codes: list[str],
    bench_kind: str,
    bench_codes: list[str] | None,
) -> tuple[float | None, float | None]:
    p0, p1 = cache.day(entry), cache.day(target)
    ret = _mean(_rets(p0, p1, codes))
    if bench_kind == "all_a":
        allr = _rets(p0, p1, None)
        bench = statistics.median(allr) if allr else None
    else:
        bench = _mean(_rets(p0, p1, list(bench_codes or [])))
    return ret, bench


def verdict_of(direction: str, ret: float | None, bench: float | None) -> str | None:
    if ret is None:
        return None
    if direction == "up":
        return "hit" if ret > 0 else "miss"
    if direction == "down":
        return "hit" if ret < 0 else "miss"
    if bench is None:
        return None
    return "hit" if ret > bench else "miss"


def settle(conn: Any, *, min_rows: int = FULL_DAY_MIN_ROWS) -> dict[str, int]:
    """全部未结算行:能结 T+1 的结 T+1,能结 T+w 的结 T+w + verdict;过期无价 ⇒ void."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, call_date, codes, direction, bench_kind, bench_codes, window_td, entry_date, settled_t1_on "
            "FROM research_call_ledger WHERE verdict IS NULL ORDER BY call_date"
        )
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return {"t1": 0, "tw": 0, "void": 0}
    days = full_days(
        conn, min(r["call_date"] for r in rows) - timedelta(days=15), min_rows=min_rows
    )
    cache = _PxCache(conn)
    n = {"t1": 0, "tw": 0, "void": 0}
    for r in rows:
        before = [d for d in days if d <= r["call_date"]]
        if not before:
            continue
        entry = before[-1]
        after = [d for d in days if d > entry]
        sets: dict[str, Any] = {"entry_date": entry}
        codes = list(r["codes"] or [])
        if r["settled_t1_on"] is None and after:
            ret, bench = _leg(cache, entry, after[0], codes, r["bench_kind"], r["bench_codes"])
            if ret is not None:
                sets.update(ret_t1=ret, bench_t1=bench, settled_t1_on=after[0])
                n["t1"] += 1
        w = int(r["window_td"])
        if len(after) >= w:
            ret, bench = _leg(cache, entry, after[w - 1], codes, r["bench_kind"], r["bench_codes"])
            v = verdict_of(r["direction"], ret, bench)
            if v is not None:
                sets.update(ret_tw=ret, bench_tw=bench, settled_tw_on=after[w - 1], verdict=v)
                n["tw"] += 1
            elif len(after) >= w + VOID_AFTER_EXTRA_TD:
                sets.update(verdict="void")
                n["void"] += 1
        cols = ", ".join(f"{k} = %({k})s" for k in sets)
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE research_call_ledger SET {cols}, updated_at = now() WHERE id = %(id)s",
                {**sets, "id": r["id"]},
            )
    return n


# ── 次日开盘入场对照(台账 #1136 ③ · 迁移 0333)────────────────────────────────────────────────
# 收盘尺入场 = 判断日收盘,而那天收盘封死涨停的票按收盘买不到(主攻篮子 87/107 · 线席 50/52 · 11-08 周会)⇒ 只能念「看对」。
# 对照列:入场日后第 1 个完整交易日**开盘**进 → 当日收盘(T+1)/ 第 w 个交易日收盘(T+w · 与收盘尺同一终点);
# 开盘即在涨停价(≥ 涨停价 − 0.001)⇒ 买不进,不计收益(篮子与全 A 对照同样剔除)· 复权同收盘尺(价 × adj_factor)。
#: 新列(与迁移 0333 `OPEN_COLUMNS` 同一份名字 · 测试钉相等)
OPEN_COLUMNS: tuple[str, ...] = (
    "ret_t1_open",
    "bench_t1_open",
    "ret_tw_open",
    "bench_tw_open",
    "open_unbuyable_n",
    "open_settled_on",
)
#: `missing_open_columns` 在表本身不存在时返回的那一项(低项 N3 · 台账 #1169:跳过该表 · 不抛 · 返回里列「表不存在」)
OPEN_TABLE_MISSING = "表不存在:research_call_ledger"
#: 开盘价距涨停价在这一内 = 开盘封板买不进(绝对容差 · 与收盘封死那一句同写法)
OPEN_LIMIT_TOL = 0.001


def missing_open_columns(conn: Any) -> list[str]:
    """开盘对照列里查询**真正落到的那张** `research_call_ledger` 缺哪几列(按 search_path 解析 `::regclass` · 不按表名扫全库).

    `db_safety.missing_columns` 只按表名查 information_schema ⇒ 同名表在别的 schema(会话私有 TEMP 表 / 别的 schema)时会被
    另一张表的列骗过(第三轮评审:测试库已迁 0333 后,「没迁」形状的 TEMP 表照样被判「列都在」)。
    表本身不存在(`to_regclass` ⇒ NULL)⇒ 跳过该表、不抛,返回 `[OPEN_TABLE_MISSING]`(调用方照「缺列」跳过,日志说清是表不在)。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        # 2026-11-12(walk-3 F9 · 低项 N3):表本身不在 ⇒ 不抛 UndefinedTable · 返回里列「表不存在」一项(不是假装六列都缺)
        cur.execute("SELECT to_regclass('research_call_ledger') IS NOT NULL AS ok")
        if not (cur.fetchone() or {}).get("ok"):
            return [OPEN_TABLE_MISSING]
        cur.execute(
            "SELECT attname FROM pg_attribute WHERE attrelid = 'research_call_ledger'::regclass "
            "AND attnum > 0 AND NOT attisdropped"
        )
        have = {str(r["attname"]) for r in cur.fetchall()}
    return [c for c in OPEN_COLUMNS if c not in have]


class _OpenCache:
    """一次结算里同一天的复权开盘 + 是否开盘即在涨停价只读一次 · {码: (复权开盘, 开盘封板)}."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn
        self.all: dict[date, dict[str, tuple[float, bool]]] = {}

    def day(self, d: date) -> dict[str, tuple[float, bool]]:
        if d not in self.all:
            with self.conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT q.code, q.open * COALESCE(q.adj_factor, 1) AS po, "
                    "(s.up_limit IS NOT NULL AND q.open >= s.up_limit - %(tol)s) AS lim "
                    "FROM daily_quotes q LEFT JOIN stk_limit_daily s "
                    "ON s.code = q.code AND s.trade_date = q.trade_date "
                    "WHERE q.trade_date = %(d)s AND q.open > 0",
                    {"d": d, "tol": OPEN_LIMIT_TOL},
                )
                self.all[d] = {
                    str(r["code"]): (float(r["po"]), bool(r["lim"]))
                    for r in cur.fetchall()
                    if r["po"]
                }
        return self.all[d]


def open_leg(
    opens: dict[str, tuple[float, bool]],
    closes: dict[str, float],
    codes: list[str],
    bench_kind: str,
    bench_codes: list[str] | None,
) -> tuple[float | None, float | None, int]:
    """纯函数:开盘进 → 目标日收盘的(篮子等权 · 对照 · 篮子里开盘封板买不进的只数)· 封板的两边都不计."""

    def rets(cs: list[str] | None) -> list[float]:
        if cs is None:
            keys: Any = opens.keys() & closes.keys()
        else:
            keys = [c for c in cs if c in opens and c in closes]
        return [closes[k] / opens[k][0] - 1.0 for k in keys if not opens[k][1] and opens[k][0] > 0]

    unbuyable = sum(1 for c in codes if c in opens and opens[c][1])
    ret = _mean(rets(codes))
    if bench_kind == "all_a":
        allr = rets(None)
        bench = statistics.median(allr) if allr else None
    else:
        bench = _mean(rets(list(bench_codes or [])))
    return ret, bench, unbuyable


def settle_open(conn: Any, *, min_rows: int = FULL_DAY_MIN_ROWS) -> dict[str, int]:
    """全部「入场日已定 ∧ 开盘腿 T+w 未结」的行:能结 T+1 的结 T+1,能结 T+w 的结 T+w(与收盘尺同一批完整交易日).

    库还没迁 0333(列缺)⇒ 不做、warning、返 `skipped`(代码先上不报错)。
    """
    miss = missing_open_columns(conn)
    if miss:
        logger.warning(
            "research_call_ledger · research_call_ledger 表不存在 ⇒ 开盘腿本轮不结"
            if miss == [OPEN_TABLE_MISSING]
            else f"research_call_ledger · 缺开盘对照列 {miss}(迁移 0333 未跑)⇒ 开盘腿本轮不结"
        )
        return {"t1": 0, "tw": 0, "skipped": 1}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, entry_date, codes, bench_kind, bench_codes, window_td FROM research_call_ledger "
            "WHERE entry_date IS NOT NULL AND open_settled_on IS NULL ORDER BY entry_date"
        )
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return {"t1": 0, "tw": 0}
    days = full_days(conn, min(r["entry_date"] for r in rows), min_rows=min_rows)
    closes = _PxCache(conn)
    opens = _OpenCache(conn)
    n = {"t1": 0, "tw": 0}
    for r in rows:
        after = [d for d in days if d > r["entry_date"]]
        if not after:
            continue
        codes = list(r["codes"] or [])
        d1 = after[0]
        sets: dict[str, Any] = {}
        ret, bench, unb = open_leg(
            opens.day(d1), closes.day(d1), codes, r["bench_kind"], r["bench_codes"]
        )
        sets.update(ret_t1_open=ret, bench_t1_open=bench, open_unbuyable_n=unb)
        n["t1"] += int(ret is not None)
        w = int(r["window_td"])
        if len(after) >= w:
            ret_w, bench_w, _ = open_leg(
                opens.day(d1), closes.day(after[w - 1]), codes, r["bench_kind"], r["bench_codes"]
            )
            # 结了(算出 / 整篮开盘封板买不进 ⇒ 空)都记日子,不每晚重扫
            sets.update(ret_tw_open=ret_w, bench_tw_open=bench_w, open_settled_on=after[w - 1])
            n["tw"] += int(ret_w is not None)
        cols = ", ".join(f"{k} = %({k})s" for k in sets)
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE research_call_ledger SET {cols}, updated_at = now() WHERE id = %(id)s",  # noqa: S608 · 列名是模块常量
                {**sets, "id": r["id"]},
            )
    return n


# ════════════════════════════════════════════════════════════════
# 读数(MCP 读口 · 证据包一行 · 周会)
# ════════════════════════════════════════════════════════════════


def _tag_sql(alias: str = "") -> str:
    """分组用的 tag 表达式:最强票旧行(DEC-330 B1 之前入账 · tag 空)按主体现场认类 —— 线级旧写法 ⇒ `line`,其余 ⇒ `research`.

    认类只在 Python 一处(`headline.strongest_pick_kind`):调用方先把窗口内旧行的线级主体算好传 `%(line_subj)s`。
    """
    a = f"{alias}." if alias else ""
    return (
        f"CASE WHEN {a}kind = 'strongest_pick' AND {a}tag IS NULL "
        f"THEN (CASE WHEN {a}subject = ANY(%(line_subj)s::text[]) THEN 'line' ELSE 'research' END) "
        f"ELSE COALESCE({a}tag, '') END"
    )


def _cutoff_sql(cutoff: date | None) -> dict[str, str]:
    """截止日的 SQL 片段(纯函数 · 常量串 · 值走 `%(cut)s` 绑定):`cutoff=None` ⇒ 全是恒真(现状).

    `call` = 只算截止日及以前的判断;`tw` / `t1` = 截止日当晚已知的结算(结算日 ≤ 截止日:结算 job 19:06 起跑,
    研判场 / 回看都在那之后);开盘腿 T+1 与收盘腿 T+1 是同一个完整交易日(`settle` / `settle_open` 同一批 `full_days`)
    ⇒ 按 `settled_t1_on` 截;`void` 没有作废日列 ⇒ 按最后更新时刻近似(北京日 ≤ 截止日)。
    """
    if cutoff is None:
        return dict.fromkeys(("call", "tw", "t1", "tw_open", "void"), "TRUE")
    return {
        "call": "call_date <= %(cut)s",
        "tw": "settled_tw_on <= %(cut)s",
        "t1": "settled_t1_on <= %(cut)s",
        "tw_open": "open_settled_on <= %(cut)s",
        "void": "(updated_at AT TIME ZONE 'Asia/Shanghai')::date <= %(cut)s",
    }


def scorecard(
    conn: Any,
    today: date,
    *,
    days_back: int = SCORE_LOOKBACK_DAYS,
    cutoff: date | None = None,
) -> dict[str, Any]:
    """近 `days_back` 日的研究层记分 · 按 kind(predict 再按来源 · court_bet 再按挂不挂研究链 · 🔴 最强票再按类
    `main` / `line` / `research` · DEC-330 B1)分组.

    `cutoff`(2026-11-12 · 回看旧日用):只算 `call_date ≤ cutoff` 的判断,且只认截止日当晚已结算的那部分
    (T+w / T+1 / 开盘腿各按自己的结算日截 · `_cutoff_sql`);`None` = 按库里现有的全算(现状)。
    """
    from src.feishu.headline import PICK_KIND_RESEARCH, strongest_pick_kind

    since = today - timedelta(days=days_back)
    cs = _cutoff_sql(cutoff)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT subject FROM research_call_ledger "
            f"WHERE kind = 'strongest_pick' AND tag IS NULL AND call_date >= %(since)s AND {cs['call']}",  # noqa: S608 · 片段是模块常量
            {"since": since, "cut": cutoff},
        )
        line_subj = [
            str(x["subject"])
            for x in cur.fetchall()
            if strongest_pick_kind(str(x["subject"]))[0] != PICK_KIND_RESEARCH
        ]
        params = {"since": since, "line_subj": line_subj, "cut": cutoff}
        settled_tw = f"verdict IN ('hit', 'miss') AND {cs['tw']}"
        cur.execute(
            f"SELECT kind, source_task, {_tag_sql()} AS tag, count(*) AS n, "
            f"count(*) FILTER (WHERE {settled_tw}) AS settled, "
            f"count(*) FILTER (WHERE verdict = 'hit' AND {cs['tw']}) AS hits, "
            f"count(*) FILTER (WHERE verdict = 'void' AND {cs['void']}) AS void, "
            f"avg(ret_tw - bench_tw) FILTER (WHERE {settled_tw}) AS ex_tw, "
            f"avg(ret_t1 - bench_t1) FILTER (WHERE settled_t1_on IS NOT NULL AND {cs['t1']}) AS ex_t1, "
            f"count(*) FILTER (WHERE settled_t1_on IS NOT NULL AND {cs['t1']}) AS settled_t1, "
            "min(call_date) AS first_call, max(call_date) AS last_call "
            f"FROM research_call_ledger WHERE call_date >= %(since)s AND {cs['call']} "  # noqa: S608 · 片段是模块常量
            "GROUP BY 1, 2, 3 ORDER BY 1, 2, 3",
            params,
        )
        rows = cur.fetchall()
        # 🔴 `#1075` ③(2026-11-02):入场 = 判断日收盘,而那天收盘封死涨停的票实际买不到 ⇒ T+1 读数偏高
        #    (现查 @11-02 近 14 日:主攻线篮子 76 只里 61 只、庭买入 37 只里 29 只入场日收在涨停价)· 只读、只印
        cur.execute(
            f"SELECT r.kind, r.source_task, {_tag_sql('r')} AS tag, "
            "sum(cardinality(r.codes)) AS n_codes, "
            "sum((SELECT count(*) FROM unnest(r.codes) c(code) "
            "     JOIN daily_quotes q ON q.code = c.code AND q.trade_date = r.entry_date "
            "     JOIN stk_limit_daily s ON s.code = c.code AND s.trade_date = r.entry_date "
            "     WHERE q.close >= s.up_limit - 0.001)) AS sealed "
            "FROM research_call_ledger r WHERE r.call_date >= %(since)s AND r.entry_date IS NOT NULL "
            f"AND {cs['call']} GROUP BY 1, 2, 3",  # noqa: S608 · 片段是模块常量
            params,
        )
        sealed = {
            (str(x["kind"]), str(x["source_task"]), str(x["tag"])): (
                int(x["sealed"] or 0),
                int(x["n_codes"] or 0),
            )
            for x in cur.fetchall()
        }
        # 🔴 台账 #1136 ③:次日开盘入场对照(迁移 0333 · 列缺 ⇒ 不印 · 不报错)
        open_by: dict[tuple[str, str, str], dict[str, Any]] = {}
        open_ready = not missing_open_columns(conn)
        if open_ready:
            t1o = f"ret_t1_open IS NOT NULL AND bench_t1_open IS NOT NULL AND {cs['t1']}"
            two = f"ret_tw_open IS NOT NULL AND bench_tw_open IS NOT NULL AND {cs['tw_open']}"
            cur.execute(
                f"SELECT kind, source_task, {_tag_sql()} AS tag, "
                f"avg(ret_t1_open - bench_t1_open) FILTER (WHERE {t1o}) AS ex_t1_open, "
                f"count(*) FILTER (WHERE {t1o}) AS settled_t1_open, "
                f"avg(ret_tw_open - bench_tw_open) FILTER (WHERE {two}) AS ex_tw_open, "
                f"count(*) FILTER (WHERE {two}) AS settled_tw_open, "
                f"sum(COALESCE(open_unbuyable_n, 0)) FILTER (WHERE {cs['t1']}) AS unbuyable_open "
                f"FROM research_call_ledger WHERE call_date >= %(since)s AND {cs['call']} "  # noqa: S608 · 片段是模块常量
                "GROUP BY 1, 2, 3",
                params,
            )
            open_by = {
                (str(x["kind"]), str(x["source_task"]), str(x["tag"])): dict(x)
                for x in cur.fetchall()
            }
        groups = []
        for r in rows:
            g = dict(r)
            g["sealed_at_entry"], g["codes_at_entry"] = sealed.get(
                (str(g["kind"]), str(g["source_task"]), str(g["tag"])), (0, 0)
            )
            if open_ready:
                o = open_by.get((str(g["kind"]), str(g["source_task"]), str(g["tag"]))) or {}
                g["ex_t1_open"], g["ex_tw_open"] = o.get("ex_t1_open"), o.get("ex_tw_open")
                g["settled_t1_open"] = int(o.get("settled_t1_open") or 0)
                g["settled_tw_open"] = int(o.get("settled_tw_open") or 0)
                g["unbuyable_open"] = int(o.get("unbuyable_open") or 0)
            for k in ("ex_tw", "ex_t1", "ex_tw_open", "ex_t1_open"):
                if k in g:
                    g[k] = None if g[k] is None else round(float(g[k]) * 100, 2)
            g["hit_rate"] = None if not g["settled"] else round(g["hits"] / g["settled"], 3)
            for k in ("first_call", "last_call"):
                g[k] = g[k].isoformat() if g[k] else None
            groups.append(g)
    return {
        "as_of": today.isoformat(),
        "days_back": days_back,
        # 截止日(None = 不截 · 按库里现有的全算)
        "cutoff": cutoff.isoformat() if cutoff else None,
        "groups": groups,
        "note": "超额单位 = 百分点(篮子收益 − 对照)· beat / 最强票 / 主攻线 / 庭买入 hit = 跑赢对照;up / down 看绝对方向 · "
        "入场 = 判断日收盘,`sealed_at_entry` / `codes_at_entry` = 入场日收在涨停价的只数(按收盘买不到 · T+1 偏高)· "
        "`ex_t1_open` / `ex_tw_open` = **次日开盘入场**对照超额(同一终点 · 开盘即涨停买不进的不计 · `unbuyable_open` 只数 · "
        "台账 #1136 ③ · 念「买得到」用它,念「看对」用收盘尺)· "
        "只是量尺,不改任何权重(DEC-226);n 小时只读方向",
    }


_KIND_ZH = {
    "strongest_pick": "最强票 vs 同链",
    "main_line": "主攻线 vs 全 A 中位",
    "predict": "PREDICT 命中",
    "court_bet": "庭买入 vs 全 A 中位",
}
_SRC_ZH = {MAINLINE_TASK: "研判场", ICR_TASK: "ICR", "daily_council": "庭"}
_TAG_ZH = {"research_linked": "挂研究链", "non_research": "不挂"}
#: 最强票按类的人话名(DEC-330 B1 · 对照不同:研究方向席对同链 · 线级对全 A 中位)
_PICK_LABEL = {
    "main": "主攻线最强票 vs 全 A 中位",
    "line": "线席最强票 vs 全 A 中位",
    "research": "研究方向席最强票 vs 同链",
}


def open_entry_text(g: dict[str, Any]) -> str:
    """一组的「次日开盘入场」对照一句(纯函数 · 台账 #1136 ③)· 没迁 / 没结 ⇒ 空串."""
    n1, nw = int(g.get("settled_t1_open") or 0), int(g.get("settled_tw_open") or 0)
    parts = []
    if n1 and g.get("ex_t1_open") is not None:
        parts.append(f"T+1 {g['ex_t1_open']:+.2f}pp(n={n1})")
    if nw and g.get("ex_tw_open") is not None:
        parts.append(f"T+w {g['ex_tw_open']:+.2f}pp(n={nw})")
    if not parts:
        return ""
    unb = int(g.get("unbuyable_open") or 0)
    tail = f"(开盘涨停买不进 {unb} 只不计)" if unb else ""
    return " · 次日开盘入场(买得到)超额 " + " / ".join(parts) + tail


def scorecard_line(card: dict[str, Any]) -> str:
    """一行人话(证据包研究记分行 · 卡面)· T+w 已结算的念命中 / 超额,T+w 未到期而 T+1 已结的念「在途 · T+1 超额」
    (2026-10-18 夜 · 首跑 44 条最强票 T+1 已结而 T+5 未到 ⇒ 原写法整组不出现,与头注「T+1 另存 · 两个都念」不符)·
    一条都没结 ⇒ 如实说「还没有已结算的」."""
    parts: list[str] = []
    for g in card.get("groups") or []:
        n_t1 = int(g.get("settled_t1") or 0)
        ex_t1 = g.get("ex_t1")
        if not g["settled"] and not n_t1:
            continue
        label = _KIND_ZH.get(g["kind"], g["kind"])
        if g["kind"] == "predict":
            label += f"({_SRC_ZH.get(g['source_task'], g['source_task'])})"
        if g["kind"] == "strongest_pick" and g["tag"] in _PICK_LABEL:
            label = _PICK_LABEL[g["tag"]]
        elif g["tag"]:
            label += f"({_TAG_ZH.get(g['tag'], g['tag'])})"
        t1 = f" · T+1 超额 {ex_t1:+.2f}pp(n={n_t1})" if ex_t1 is not None and n_t1 else ""
        if g.get("sealed_at_entry"):
            t1 += f" · 入场日收盘封死 {g['sealed_at_entry']}/{g['codes_at_entry']} 只(按收盘买不到 · T+1 偏高)"
        t1 += open_entry_text(g)
        if g["settled"]:
            ex = f" · 超额 {g['ex_tw']:+.2f}pp" if g["ex_tw"] is not None else ""
            parts.append(f"{label} {g['hits']}/{g['settled']}{ex}{t1}")
        else:
            parts.append(f"{label} 在途 {g['n']} 条(T+w 未到期){t1}")
    if not parts:
        pending = sum(int(g["n"]) for g in card.get("groups") or [])
        return f"研究层记分(近 {card.get('days_back')} 日):还没有已结算的判断(在途 {pending} 条 · T+w 到期才结)"
    return (
        f"研究层记分(近 {card.get('days_back')} 日 · T+w 结算 · 跑赢对照 / 已结算 · T+1 另列):"
        + " · ".join(parts)
    )


@scheduled_job(
    trigger="cron",
    operation="research_call_ledger",
    trading_day_only=False,  # 周日也跑:收周日 ICR 的 PREDICT 行,周会读得到
    hour="19-22",
    minute="6",
)
def job_research_call_ledger() -> dict[str, Any]:
    """每日 19 ~ 22 点每小时(:06)· 收研究层判断 + 结算(18:45 行情 EOD 回填之后 · 19:30 周会之前)."""
    from src.core.time_utils import today_cn

    t = today_cn()
    with db_session() as conn:
        got = ingest(conn, t)
        conn.commit()
        n = settle(conn)
        conn.commit()
        # 台账 #1136 ③ · 次日开盘入场对照腿(列缺 ⇒ 跳过不报错)· 失败只少这一腿,不回滚已结的收盘尺
        n_open: dict[str, Any]
        try:
            n_open = dict(settle_open(conn))
            conn.commit()
        except Exception as e:  # noqa: BLE001
            conn.rollback()
            n_open = {"error": f"{type(e).__name__}: {e!s:.120}"}
            logger.warning(f"research_call_ledger · 开盘对照腿没结成 · {n_open['error']}")
    logger.info(f"research_call_ledger · 收件 {got} · 结算 {n} · 开盘对照 {n_open}")
    return {"status": "ok", "ingested": got, "settled": n, "settled_open": n_open}


__all__ = [
    "CALL_KINDS",
    "FULL_DAY_MIN_ROWS",
    "INGEST_LOOKBACK_DAYS",
    "OPEN_COLUMNS",
    "OPEN_TABLE_MISSING",
    "SCORE_LOOKBACK_DAYS",
    "VOID_AFTER_EXTRA_TD",
    "WINDOW_TD",
    "RETIRED_SOURCES",
    "calls_from_icr",
    "calls_from_mainline",
    "full_days",
    "ingest",
    "job_research_call_ledger",
    "missing_open_columns",
    "open_entry_text",
    "open_leg",
    "scorecard",
    "scorecard_line",
    "settle",
    "settle_open",
    "verdict_of",
]
