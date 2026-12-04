"""系统自测 EPS 影子对账账本(DEC-144 §5 ② · 2026-09-18 票级接全 · 每日 18:12 · 0-LLM · 信心计不是闸)

## 病

DEC-144 §5 ② 说「matured 后比 system_eps / consensus_eps / actual 三者偏差,跑影子回测标定 LLM EPS 的系统性偏差」——
立于 2026-06-20,到 2026-09-18 现查 **src 0 行**从没建过。而 `active_directions` 只存**最新一版** `system_eps_forward`
(ICR 每周重写即覆盖),点估计的历史留不下来 ⇒ 「方法对不对」这个问题永远没有数据。

## 做什么(三步 · 每步各自独立 · 失败留痕不拖垮别的步)

1. **快照**:扫 active 方向的 `key_stocks[].system_eps_forward`(票级)与带 `code` 的方向级
   `valuation_anchor.system_eps_forward`(锚票镜像),按 (code, fy, as_of, level, direction_key) **只写一次**
   (`ON CONFLICT DO NOTHING` · 同一份点估计不重复入账);新入账的行同批记**快照当时**的券商同财年中位与家数
   (`consensus_forward.forward_eps` 单一口径 · 新鲜度筛)。
2. **回填实际**:`actual_eps IS NULL` 的行,财年年报(`financial_statements` `<fy>Q4`)出了填 `annual_report`,
   没年报有快报(`earnings_express` `<fy>-12-31`)填 `express`;都没有就留空(matured 与否由这一列判)。
3. **渲染读方表** `var/outputs/eps_shadow-latest.md`(周会 §3 Read):逐行 system base vs 券商中位 vs 实际;
   matured **n<5 只列明细不下结论**,≥5 才印偏差均值 / 中位(rule of three · 与 `SYSTEM_NOW` §0 第 10 条同源)。

## 边界(DEC-144 §5 · EPS_DUAL_COLUMN_SPEC §5 · 一个字不变)

- **信心计不是闸**:本表只供周会念读数与用户裁(略);不据它改目标价、不据它提权 system_eps
  (§5 ③ 提权另走 DEC)。`system_eps` 永不进 RR / 任何自动数值项。
- 方向级没带 `code` 的 `system_eps_forward` **不入账**(不知道它说的是哪只票,猜了就是编数据);计数印在回执里。
- 快照时无券商覆盖 ⇒ `consensus_eps` NULL 如实留空(那正是「孤证」的账面形态)。
- 🔴 2026-10-31 起 `consensus_forward` 不再剔除亏损预测:券商同财年中位 ≤ 0(转亏)时 `consensus_eps` **如实记负值**
  (此前该票会静默回退到旧的正 EPS)。读方 `pct_gap` 对分母 ≤ 0 返 None(不算偏差百分比),`below_realized` 不区分正负。
"""

from __future__ import annotations

import statistics
from datetime import date as date_type
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.consensus_forward import forward_eps
from src.db.pool import transactional
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_PATH = _ROOT / "var" / "outputs" / "eps_shadow-latest.md"

#: matured 样本少于它只列明细不下结论(n=5 全对也只排除「事故率 >45%」· rule of three)
MIN_MATURED_FOR_STATS = 5

#: 扫 active 方向的两种 system_eps_forward 载体(与 `evidence_pack._SQL_SYS_EPS` 同一对谓词,那边按 code 过滤)
SQL_SCAN_SEF = """
SELECT ks->>'code' AS code, ad.direction_key, ks->'system_eps_forward' AS sef, 'stock' AS level
FROM active_directions ad, jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) ks
WHERE ad.status = 'active' AND ks->>'code' IS NOT NULL
  AND jsonb_typeof(ks->'system_eps_forward') = 'object'
UNION ALL
SELECT ad.valuation_anchor->'system_eps_forward'->>'code' AS code, ad.direction_key,
       ad.valuation_anchor->'system_eps_forward' AS sef, 'direction' AS level
FROM active_directions ad
WHERE ad.status = 'active'
  AND jsonb_typeof(ad.valuation_anchor->'system_eps_forward') = 'object'
"""

SQL_INSERT = """
INSERT INTO eps_shadow_ledger
    (code, fy, as_of, level, direction_key, eps_bear, eps_base, eps_bull, method)
VALUES (%(code)s, %(fy)s, %(as_of)s, %(level)s, %(direction_key)s,
        %(eps_bear)s, %(eps_base)s, %(eps_bull)s, %(method)s)
ON CONFLICT (code, fy, as_of, level, direction_key) DO NOTHING
RETURNING id
"""

SQL_FILL_CONSENSUS = """
UPDATE eps_shadow_ledger
SET consensus_eps = %(eps)s, consensus_n = %(n)s, consensus_as_of = %(d)s, updated_at = now()
WHERE id = %(id)s
"""

#: 实际 EPS:年报优先(`<fy>Q4` 报告期的 eps 是全年累计),缺则快报 `<fy>-12-31`
SQL_ACTUAL_CANDIDATES = """
SELECT l.id, l.code, l.fy,
       fs.eps            AS ar_eps,
       fs.announcement_date AS ar_date,
       ex.diluted_eps    AS ex_eps,
       ex.ann_date       AS ex_date
FROM eps_shadow_ledger l
LEFT JOIN LATERAL (
    SELECT eps, announcement_date FROM financial_statements f
    WHERE f.code = l.code AND f.report_period = l.fy::text || 'Q4' AND f.eps IS NOT NULL
    ORDER BY announcement_date DESC NULLS LAST LIMIT 1
) fs ON TRUE
LEFT JOIN LATERAL (
    SELECT diluted_eps, ann_date FROM earnings_express e
    -- `end_date` 是 text(真库 'YYYYMMDD' · 2026-09-18 现查 86/86 行)· 去非数字后比,ISO 写法也认
    WHERE e.code = l.code AND regexp_replace(e.end_date::text, '[^0-9]', '', 'g') = l.fy::text || '1231'
      AND e.diluted_eps IS NOT NULL
    ORDER BY ann_date DESC NULLS LAST LIMIT 1
) ex ON TRUE
WHERE l.actual_eps IS NULL AND (fs.eps IS NOT NULL OR ex.diluted_eps IS NOT NULL)
"""

SQL_FILL_ACTUAL = """
UPDATE eps_shadow_ledger
SET actual_eps = %(eps)s, actual_source = %(src)s, actual_ann_date = %(d)s, updated_at = now()
WHERE id = %(id)s
"""

#: 🔴 #865(2026-10-12)· 同财年**已实现**累计 EPS(最新一份 Q1~Q3 报告期 · A 股季报累计口径)= 量级锚。
#:   周会 10-11 把 001309 德明利 fy2026 system 44.58 vs 券商中位 3.26(+1265.8%)、688525 佰维存储 28.89 vs 7.97 疑为
#:   「system 写错量级」;现查 PG:两票 2026Q2 累计 EPS 已是 26.76 / 15.28(pe_ttm 11.2 / 10.5)⇒ system 与已实现同量级,
#:   是券商中位(n=2 / 13)过期、低于本年已实现。表里不放这个锚,读的人只能拿 gap% 猜谁错。
SQL_ALL_ROWS = """
SELECT l.*, s.name, y.ytd_eps, y.ytd_period
FROM eps_shadow_ledger l
LEFT JOIN stocks s ON s.code = l.code
LEFT JOIN LATERAL (
    SELECT f.eps AS ytd_eps, f.report_period AS ytd_period
    FROM financial_statements f
    WHERE f.code = l.code
      AND f.report_period IN (l.fy::text || 'Q1', l.fy::text || 'Q2', l.fy::text || 'Q3')
      AND f.eps IS NOT NULL
    ORDER BY f.report_period DESC LIMIT 1
) y ON TRUE
ORDER BY l.code, l.fy, l.as_of DESC, l.level
"""


def below_realized(est: float | None, ytd: float | None) -> bool:
    """全年预测 < 本年已实现累计(且已实现为正)⇒ 该预测大概率过期(纯函数)· 任一缺 ⇒ False(不猜)."""
    return est is not None and ytd is not None and ytd > 0 and est < ytd


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fy(v: Any) -> int | None:
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError):
        return None
    return n if 2000 <= n <= 2100 else None


def _as_of(v: Any) -> date_type | None:
    if isinstance(v, date_type):
        return v
    try:
        return date_type.fromisoformat(str(v).strip()[:10])
    except (TypeError, ValueError):
        return None


def row_from_sef(
    code: Any, direction_key: Any, level: str, sef: Any
) -> tuple[dict[str, Any] | None, str | None]:
    """一份 system_eps_forward → 待入账行;不合格返 (None, 原因)(纯函数 · 单测钉每个拒因)."""
    if not isinstance(sef, dict):
        return None, "sef 非 dict"
    c = str(code or "").strip()
    if not c:
        return None, "无 code(方向级未带 code · 不知道说的是哪只票)"
    fy = _fy(sef.get("fy"))
    if fy is None:
        return None, "fy 不可解析"
    as_of = _as_of(sef.get("as_of"))
    if as_of is None:
        return None, "as_of 不可解析"
    _e = sef.get("eps")
    eps: dict[str, Any] = _e if isinstance(_e, dict) else {}
    base = _f(eps.get("base"))
    if base is None:
        return None, "eps.base 空(三档可 null 但 base 空就没有可对账的点)"
    return (
        {
            "code": c,
            "fy": fy,
            "as_of": as_of,
            "level": level,
            "direction_key": str(direction_key or ""),
            "eps_bear": _f(eps.get("bear")),
            "eps_base": base,
            "eps_bull": _f(eps.get("bull")),
            "method": (str(sef.get("method")) if sef.get("method") else None),
        },
        None,
    )


def consensus_for_fy(fwd_row: dict[str, Any] | None, fy: int) -> tuple[float | None, int | None]:
    """`consensus_forward.forward_eps` 一行里取与 fy 同财年的中位与家数;财年对不上返 (None, None)(纯函数)."""
    if not fwd_row:
        return None, None
    if fwd_row.get("fy1_year") == fy:
        n = fwd_row.get("n_org_fy1")
        return _f(fwd_row.get("eps_fy1")), (int(n) if isinstance(n, (int, float)) else None)
    if fwd_row.get("fy2_year") == fy:
        n = fwd_row.get("n_org_fy2")
        return _f(fwd_row.get("eps_fy2")), (int(n) if isinstance(n, (int, float)) else None)
    return None, None


def pct_gap(a: float | None, b: float | None) -> float | None:
    """a 相对 b 的偏差 %(b ≤0 / 缺 ⇒ None)· 纯函数."""
    if a is None or b is None or b <= 0:
        return None
    return round((a / b - 1.0) * 100.0, 1)


def snapshot(conn: psycopg.Connection[Any], today: date_type) -> dict[str, Any]:
    """步 1:扫方向图 → 新入账 + 记快照时的券商中位."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(SQL_SCAN_SEF)
        scanned = cur.fetchall()
    rows: list[dict[str, Any]] = []
    skipped: dict[str, int] = {}
    for r in scanned:
        row, why = row_from_sef(r["code"], r["direction_key"], str(r["level"]), r["sef"])
        if row is None:
            skipped[str(why)] = skipped.get(str(why), 0) + 1
            continue
        rows.append(row)
    inserted: list[tuple[int, dict[str, Any]]] = []
    with conn.cursor(row_factory=dict_row) as cur:
        for row in rows:
            cur.execute(SQL_INSERT, row)
            got = cur.fetchone()
            if got is not None:
                inserted.append((int(got["id"]), row))
    if inserted:
        fwd = forward_eps(conn, sorted({r["code"] for _i, r in inserted}), today)
        with conn.cursor() as cur:
            for rid, row in inserted:
                eps, n = consensus_for_fy(fwd.get(row["code"]), int(row["fy"]))
                cur.execute(SQL_FILL_CONSENSUS, {"eps": eps, "n": n, "d": today, "id": rid})
    return {
        "scanned": len(scanned),
        "eligible": len(rows),
        "inserted": len(inserted),
        "skipped": skipped,
        "stock_level_scanned": sum(1 for r in scanned if r["level"] == "stock"),
        "direction_level_scanned": sum(1 for r in scanned if r["level"] == "direction"),
    }


def fill_actuals(conn: psycopg.Connection[Any]) -> int:
    """步 2:年报 / 快报出来的行填实际 EPS · 返填了几行."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(SQL_ACTUAL_CANDIDATES)
        cands = cur.fetchall()
    n = 0
    with conn.cursor() as cur:
        for c in cands:
            if c["ar_eps"] is not None:
                params = {
                    "eps": c["ar_eps"],
                    "src": "annual_report",
                    "d": c["ar_date"],
                    "id": c["id"],
                }
            else:
                params = {"eps": c["ex_eps"], "src": "express", "d": c["ex_date"], "id": c["id"]}
            cur.execute(SQL_FILL_ACTUAL, params)
            n += 1
    return n


def _fmt(v: Any, nd: int = 2) -> str:
    f = _f(v)
    return "—" if f is None else f"{f:.{nd}f}"


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v:+.1f}%"


def render_md(rows: list[dict[str, Any]], *, generated_at: str) -> str:
    """读方表(纯函数 · 单测喂样本行)."""
    matured = [r for r in rows if _f(r.get("actual_eps")) is not None]
    lines = [
        f"# EPS 影子对账 · system_eps_forward vs 券商中位 vs 实际 · 生成 {generated_at} 北京"
        "(DEC-144 §5 ② · 信心计不是闸 · `eps_shadow_ledger` 18:12 日跑写)",
        "",
        f"- 账本 **{len(rows)}** 行(票级 {sum(1 for r in rows if r.get('level') == 'stock')} · "
        f"方向级带 code {sum(1 for r in rows if r.get('level') == 'direction')})· "
        f"已有实际 EPS(matured)**{len(matured)}** 行 · 快照时无券商同财年覆盖 "
        f"{sum(1 for r in rows if _f(r.get('consensus_eps')) is None)} 行(孤证 · 如实空)",
    ]
    if len(matured) >= MIN_MATURED_FOR_STATS:
        sys_err = [
            g
            for g in (pct_gap(_f(r["eps_base"]), _f(r["actual_eps"])) for r in matured)
            if g is not None
        ]
        con_err = [
            g
            for g in (pct_gap(_f(r["consensus_eps"]), _f(r["actual_eps"])) for r in matured)
            if g is not None
        ]
        if sys_err:
            lines.append(
                f"- **system base vs 实际**:n={len(sys_err)} · 均值 {statistics.mean(sys_err):+.1f}% · "
                f"中位 {statistics.median(sys_err):+.1f}%(正 = 系统偏乐观)"
            )
        if con_err:
            lines.append(
                f"- **券商中位 vs 实际**:n={len(con_err)} · 均值 {statistics.mean(con_err):+.1f}% · "
                f"中位 {statistics.median(con_err):+.1f}%(同一批票 · 对照)"
            )
    else:
        lines.append(
            f"- matured **{len(matured)} < {MIN_MATURED_FOR_STATS}**:只列明细,**不下「偏乐观 / 偏悲观」结论**"
            "(n=5 全对也只排除事故率 >45% · rule of three)· 财年年报次年 4 月底才出,2026 财年的对账在 2027Q2 前只有「system vs 券商」有数"
        )
    stale_cons = sum(
        1 for r in rows if below_realized(_f(r.get("consensus_eps")), _f(r.get("ytd_eps")))
    )
    stale_sys = sum(1 for r in rows if below_realized(_f(r.get("eps_base")), _f(r.get("ytd_eps"))))
    lines.append(
        f"- 量级锚(#865 · 本年已实现累计 EPS):券商中位 **低于** 本年已实现 {stale_cons} 行 · system base 低于本年已实现 "
        f"{stale_sys} 行 —— 全年预测低于前几季已实现累计,通常是那个预测**过期**(不是另一方量级错);gap% 大先看这一格"
    )
    lines += [
        "",
        "| code | name | fy | 级 | as_of | base(bear~bull) | 券商中位(n) | gap%(sys/券商) | 本年已实现(期) | 实际(源@日) | sys 误差% | 券商误差% |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        base, cons, act = _f(r.get("eps_base")), _f(r.get("consensus_eps")), _f(r.get("actual_eps"))
        ytd = _f(r.get("ytd_eps"))
        ytd_txt = "—"
        if ytd is not None:
            marks = []
            if below_realized(cons, ytd):
                marks.append("⚠️券商<已实现")
            if below_realized(base, ytd):
                marks.append("⚠️sys<已实现")
            ytd_txt = f"{ytd:.2f}({str(r.get('ytd_period') or '?')}){' ' + ' '.join(marks) if marks else ''}"
        n = r.get("consensus_n")
        act_txt = "—"
        if act is not None:
            src = {"annual_report": "年报", "express": "快报"}.get(
                str(r.get("actual_source")), str(r.get("actual_source"))
            )
            d = r.get("actual_ann_date")
            act_txt = f"{act:.2f}({src}@{str(d)[5:] if d else '?'})"
        lines.append(
            f"| {r.get('code')} | {r.get('name') or '—'} | {r.get('fy')} | "
            f"{'票级' if r.get('level') == 'stock' else '方向级'} | {str(r.get('as_of'))[:10]} | "
            f"{_fmt(base)}({_fmt(r.get('eps_bear'))}~{_fmt(r.get('eps_bull'))}) | "
            f"{_fmt(cons)}({n if n is not None else '—'}) | {_pct(pct_gap(base, cons))} | {ytd_txt} | {act_txt} | "
            f"{_pct(pct_gap(base, act))} | {_pct(pct_gap(cons, act))} |"
        )
    lines += [
        "",
        "> 读法:gap% = system base 相对券商中位(正 = 系统比券商乐观);本年已实现 = 同财年最新 Q1~Q3 累计 EPS(量级锚 · #865:"
        "预测低于它标 ⚠️,多半是那个预测过期);误差% = 相对实际。**只念读数**:采信系统 / 采信券商 /"
        " 存疑是用户在卡上的裁(DEC-144 D3);不据本表改目标价、不据本表提权 system_eps(§5 ③ 另走 DEC)。"
        " 票级行要等夜链重研位估值建模每只 key_stock 各产一份才有(2026-09-18 起 spec 要求)。",
    ]
    return "\n".join(lines)


@transactional(operation="eps_shadow_ledger_run")
def run_eps_shadow_ledger(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    today = today_cn()
    snap = snapshot(conn, today)
    filled = fill_actuals(conn)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(SQL_ALL_ROWS)
        rows = [dict(r) for r in cur.fetchall()]
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        render_md(rows, generated_at=now_cn().strftime("%Y-%m-%d %H:%M")), encoding="utf-8"
    )
    matured = sum(1 for r in rows if _f(r.get("actual_eps")) is not None)
    logger.info(
        f"[eps_shadow_ledger] 扫 {snap['scanned']}(票级 {snap['stock_level_scanned']} · 方向级 "
        f"{snap['direction_level_scanned']})· 合格 {snap['eligible']} · 新入账 {snap['inserted']} · "
        f"跳过 {snap['skipped']} · 回填实际 {filled} · 账本 {len(rows)} 行 matured {matured} → {OUTPUT_PATH.name}"
    )
    return {
        "status": "ok",
        **snap,
        "filled_actual": filled,
        "ledger_rows": len(rows),
        "matured": matured,
        "file": str(OUTPUT_PATH),
    }


@scheduled_job(
    trigger="cron",
    operation="eps_shadow_ledger",
    trading_day_only=False,
    day_of_week="*",
    hour=18,
    minute=12,
)
def job_eps_shadow_ledger() -> dict[str, Any]:
    """每日 18:12(周锚日 ICR 上午写完方向图后当天即快照;非交易日照跑,年报 / 快报回填不看交易日)."""
    return run_eps_shadow_ledger()


__all__ = [
    "MIN_MATURED_FOR_STATS",
    "OUTPUT_PATH",
    "below_realized",
    "consensus_for_fy",
    "fill_actuals",
    "pct_gap",
    "render_md",
    "row_from_sef",
    "run_eps_shadow_ledger",
    "snapshot",
]
