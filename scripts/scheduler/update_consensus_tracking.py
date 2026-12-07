"""DEC-056 D-3 · KB consensus-tracking 死目录复活脚本

⚠️ DEC-056 钦定(2026-05-06)· 重大变更需用户当场拍板
   详见 docs/decisions/DEC-056-third-party-data-max-integration.md

定时:**每交易日 EOD 18:00**(DEC-109 Phase 1c 钦定 2026-06-02 · 用户拍板每天拍不每周)
  · scheduler cron(APScheduler · job_consensus_snapshot_daily 注册 · scripts/scheduler/main.py import 触发)
  · 原 DEC-056 设计周日 9:00 但 writer 从没注册(只手跑 1 次冻结)→ Phase 1c 治本注册 + 改每日

业务流程:
1. 列出目标股票池(持仓 6 + 候选 4 + 行业代表 ~50 + 历史十倍股案例 ~50 ≈ 100+)
2. iFinD 问财全市场一致预期(DEC-230 · 每个年度一次调用 · 2026 / 2027 / 2028 三次返全 A)
3. 写入 PG consensus_history 表(本周 ISO 周快照 · UPSERT 防重复)
4. 写入 KB knowledge-base/consensus-tracking/<code>/history.md(append 周记录)
5. 同步更新 stocks 表(forward_pe / 相对年 consensus_base_year + consensus_eps_fy1/fy2/fy3 · 旧列 consensus_eps_2026/27 按绝对年双写 / coverage_count / pe_digestion)
6. 失败列表统计 + 跳过(单股失败不阻塞其他)

让 KB consensus-tracking/ 死目录复活:
- README 5 模式 5 信号已设计 · case 全 TODO
- scheduler routine 写入后 · skill-83 + Hook_201 真有数据可用
- 跨 session 永久累积(不是单 session 在线数据)
"""

from __future__ import annotations

import datetime as _dt
import logging
import math
import sys
import time
from pathlib import Path
from typing import Any

# 项目根注入 sys.path(给 ad-hoc 脚本跑)
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.core.logging import get_logger  # noqa: E402
from src.core.time_utils import today_cn  # noqa: E402
from src.scheduler.registry import scheduled_job  # noqa: E402

logger = get_logger("rule_engine")

KB_BASE = ROOT / "knowledge-base" / "consensus-tracking"
TARGET_PE_ANCHOR = 30.0  # PE 消化年数 · target_pe = 30 (A 股成长股锚点)


def _iso_week(d: _dt.date) -> str:
    """ISO week format 'YYYY-Www' 例 '2026-W18'"""
    iso = d.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _to_float(v: Any) -> float | None:
    """安全 float · 拿不到写 None(**不写 0**:0 会让 forward_pe 变成除零或一个假数)."""
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _calc_pe_digestion(
    forward_pe: float | None, eps_now: float | None, eps_next: float | None
) -> float | None:
    """PE 消化年数 · log(forward_pe/30) / log(1+cagr) · target=30.

    🔴 **2026-09-08 修**:原实现 `if forward_pe is None or forward_pe <= 30: return 0.0`
       把**「不知道前瞻 PE」和「前瞻 PE 已经低于锚点」写成了同一个答案 0.0**,
       而 0.0 的读法是「**已经便宜,零年就消化完**」—— 一个很强的正面结论。
       ⇒ 一只算不出前瞻 PE 的票(无券商覆盖 / 亏损预测 / 无价)会拿到
         与一只真便宜的票**一模一样**的读数,而没有任何东西会报错。
       这正是本轮全域治的那台机器:**缺失被渲染成了一个确定的答案**。
    """
    if forward_pe is None:
        return None  # 不知道 —— 不是「已便宜」
    if forward_pe <= TARGET_PE_ANCHOR:
        return 0.0  # 已便宜
    if eps_now is None or eps_next is None or eps_now <= 0:
        return None
    cagr = (eps_next / eps_now) - 1.0
    if cagr <= 0:
        return None  # 负增长无法消化
    try:
        return round(math.log(forward_pe / TARGET_PE_ANCHOR) / math.log(1 + cagr), 2)
    except (ValueError, ZeroDivisionError):
        return None


def _list_target_stocks() -> list[tuple[str, str]]:
    """从 PG holdings + candidate_pool + 历史十倍股案例 列出目标股票

    返回 list[(code, name)] · 失败返 [] · 不阻塞 routine
    """
    targets: list[tuple[str, str]] = []
    try:
        # PG holdings
        from src.db import holdings as holdings_db

        for h in holdings_db.list_active():
            code = str(h.get("code") or "")
            name = str(h.get("name") or code)
            if code:
                targets.append((code, name))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"holdings 拉取失败 · {type(e).__name__}: {e}")

    try:
        # PG candidate_pool
        from src.db import candidate_pool as candidate_pool_db

        for c in candidate_pool_db.list_in_pool():
            code = str(c.get("code") or "")
            name = str(c.get("name") or code)
            if code and code not in {t[0] for t in targets}:
                targets.append((code, name))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"candidate_pool 拉取失败 · {type(e).__name__}: {e}")

    # 行业代表股(从 KB companies/ 已有目录推断)
    companies_kb = ROOT / "knowledge-base" / "companies"
    if companies_kb.exists():
        for entry in companies_kb.iterdir():
            if not entry.is_dir():
                continue
            # 目录名格式 <6位代码>_<名称拼音>
            parts = entry.name.split("_", 1)
            if len(parts) < 2:
                continue
            code = parts[0]
            if len(code) == 6 and code.isdigit():
                name = parts[1].replace("_", "")
                if code not in {t[0] for t in targets}:
                    targets.append((code, name))

    return targets


#: 🔴 W1a(2026-11-23 · B2 §10):年度不再写死 —— 按快照日(北京)所在年推 (当年, 次年, 再次年),问财逐年各问一次。
#: 写进 consensus_history 的相对年列 base_year + eps_fy1/fy2/fy3(迁移 0340)· 旧列 year_2026/2027/2028 只在该年度在这三年里时双写。
#: 旧列名里的年份(表结构遗留 · 铁律 35 不删):
LEGACY_YEAR_COLUMNS: tuple[int, ...] = (2026, 2027, 2028)


def consensus_years(today: _dt.date | None = None) -> tuple[int, int, int]:
    """这一轮问哪三个年度 = (当年, 次年, 再次年) · 当年按北京日期."""
    y = (today or today_cn()).year
    return (y, y + 1, y + 2)


WC_RETRY_ON_4001 = 1
WC_RETRY_WAIT_S = 5


def _wencai_col(row: dict[str, Any], label: str) -> Any:
    for k, v in row.items():
        if str(k).startswith(label):
            return v
    return None


def consensus_rows_by_code(year: int, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """问财一个年度的全市场行 → `{code: {mean, lo, hi, n}}`(纯函数 · 四列全空 = 无覆盖不出)."""
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        code = str(r.get("股票代码") or "").split(".")[0]
        if len(code) != 6 or not code.isdigit():
            continue
        mean = _to_float(_wencai_col(r, "预测每股收益平均值"))
        lo = _to_float(_wencai_col(r, "预测每股收益最小值"))
        hi = _to_float(_wencai_col(r, "预测每股收益最大值"))
        n = _to_float(_wencai_col(r, "预测家数"))
        if mean is None and lo is None and hi is None:
            continue
        out[code] = {"mean": mean, "lo": lo, "hi": hi, "n": int(n) if n is not None else None}
    return out


def merge_consensus_years(
    by_year: dict[int, dict[str, dict[str, Any]]],
) -> dict[str, dict[str, Any]]:
    """逐年结果 → 表行 dict(纯函数)· 旧列:`year_<年>` 只写旧列名里有的年度 · `org_count` 取基年(最早那一年)·
    `min/max_eps_2026` 只在问了 2026 年度时写 · `industry_avg` iFinD 不给恒 None;相对年列另由 `relative_year_columns` 补."""
    codes = set().union(*(set(v) for v in by_year.values())) if by_year else set()
    base = min(by_year) if by_year else None
    out: dict[str, dict[str, Any]] = {}
    for code in codes:
        d: dict[str, Any] = {
            "year_2026": None,
            "year_2027": None,
            "year_2028": None,
            "org_count": 0,
            "min_eps_2026": None,
            "max_eps_2026": None,
            "industry_avg": None,
        }
        for year, rows in by_year.items():
            got = rows.get(code)
            if got is None:
                continue
            if year in LEGACY_YEAR_COLUMNS:
                d[f"year_{year}"] = got["mean"]
            if year == base:
                d["org_count"] = got["n"] or 0
            if year == 2026:
                d["min_eps_2026"] = got["lo"]
                d["max_eps_2026"] = got["hi"]
        out[code] = d
    return out


def relative_year_columns(
    by_year: dict[int, dict[str, dict[str, Any]]], base_year: int
) -> dict[str, dict[str, Any]]:
    """逐年结果 → 相对年列(纯函数 · W1a):base_year · eps_fy1(基年)/ fy2 / fy3 · min/max_eps_fy1."""
    codes = set().union(*(set(v) for v in by_year.values())) if by_year else set()
    out: dict[str, dict[str, Any]] = {}
    for code in codes:
        d: dict[str, Any] = {"base_year": base_year}
        for k in (1, 2, 3):
            got = (by_year.get(base_year + k - 1) or {}).get(code)
            d[f"eps_fy{k}"] = got["mean"] if got else None
        g1 = (by_year.get(base_year) or {}).get(code)
        d["min_eps_fy1"] = g1["lo"] if g1 else None
        d["max_eps_fy1"] = g1["hi"] if g1 else None
        out[code] = d
    return out


def _fetch_consensus_all() -> dict[str, dict[str, Any]]:
    """iFinD 问财全市场一致预期(DEC-230 · 取代逐票 akshare 同花顺页面)· 回报年度不对 ⇒ 抛错(不写错年份)."""
    from src.fetch.ifind_http import IfindAPIError, ths_wc

    by_year: dict[int, dict[str, dict[str, Any]]] = {}
    years = consensus_years()
    for year in years:
        q = f"{year}年预测每股收益平均值 {year}年预测每股收益最大值 {year}年预测每股收益最小值 {year}年预测机构数"
        for attempt in range(WC_RETRY_ON_4001 + 1):
            try:
                rows, td = ths_wc(q, caller="consensus_tracking")
                break
            except IfindAPIError as e:
                # 🔴 2026-10-15 18:00:2028 年度一问 -4001 整轮失败(当天三个年度快照全丢)· 18:5x 同句重问返 5,581 行
                #   ⇒ 瞬时 -4001 原地重试一次;再失败照旧冒泡(「不写半份」不变)
                if e.errorcode != -4001 or attempt >= WC_RETRY_ON_4001:
                    raise
                logger.warning(f"consensus · {year} 年度问财 -4001 · {WC_RETRY_WAIT_S}s 后重试一次")
                time.sleep(WC_RETRY_WAIT_S)
        if td and str(td) != f"{year}1231":
            raise RuntimeError(f"问财一致预期回报年度 {td} ≠ {year}1231")
        by_year[year] = consensus_rows_by_code(year, rows)
    merged = merge_consensus_years(by_year)
    for code, rel in relative_year_columns(by_year, years[0]).items():
        merged[code].update(rel)
    return merged


#: 评级分布滚动窗(交易日无关的自然日)· 一个季度 = 券商覆盖的自然刷新周期
RATING_DIST_WINDOW_DAYS = 90


def _fetch_rating_dist(code: str, snapshot: _dt.date) -> dict[str, int] | None:
    """近 `RATING_DIST_WINDOW_DAYS` 天该票的券商评级分布 —— 走 PG `research_reports`。

    🔴 **2026-09-08 补(pending_work#488)**:`consensus_history.rating_dist` 自 0008 建列起
    **11,697 行 0 个非空**,而同表 `year_2027`(11,626)/ `min_eps_2026`(11,694)都有值
    ⇒ 不是整表没写,是**单列没写**。

    一致预期截面源不给评级(旧源同花顺页面只返 6 列 · 现源 iFinD 问财同样没有评级列)
    ⇒ **本源不供**,不是写方漏映射。

    ⇒ 换源现算:本库 `research_reports` 有 10,195 条研报 / 1,600 只票带评级
    (买入 2,726 · 增持 2,449 · 持有 642 · 中性 124)。

    ⚠️ **两条口径纪律**:
    ① 空串评级(4,254 行 = 研报没给评级)**不计入分母** —— 它不是一档评级;
    ② 窗内一条带评级的研报都没有 ⇒ 返 `None` 写 NULL,**不写 `{}`** ——
       `{}` 的读法是「有覆盖但零家看多」,那是一个很强的负面结论,
       而真相是「这只票近 90 天没有券商写过评级」(机器① 缺失不许渲染成确定答案)。

    ⚠️ **provenance 与本表其余列不同**:其余列来自 iFinD 问财一致预期截面(DEC-230 · 此前同花顺页面),本列来自研报库
    ——两者都是「卖方观点」但不是同一次采集。窗口与来源写在这里与列注释(0233),
    读方按 `RATING_DIST_WINDOW_DAYS` 解释,不许当成「当日新增评级」。
    """
    try:
        from src.db.pool import db_session

        since = snapshot - _dt.timedelta(days=RATING_DIST_WINDOW_DAYS)
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT rating, count(*) AS n FROM research_reports "
                "WHERE code = %(code)s AND publish_date > %(since)s AND publish_date <= %(snap)s "
                "  AND rating IS NOT NULL AND btrim(rating) <> '' "
                "GROUP BY rating",
                {"code": code, "since": since, "snap": snapshot},
            )
            rows = cur.fetchall()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"  rating_dist {code} 取不到 · {type(e).__name__}: {str(e)[:120]}")
        return None
    dist = {str(r["rating"]).strip(): int(r["n"]) for r in rows}
    return dist or None


def _write_pg_consensus_history(code: str, snapshot: _dt.date, data: dict[str, Any]) -> bool:
    """写 PG consensus_history 表(UPSERT)· 失败返 False · 不阻塞

    用 db_session()(从 keyring 读 pg_password · 跟 hook helper 同款 · DEC-056 P1 修复)
    """
    try:
        from psycopg.types.json import Jsonb

        from src.db.pool import db_session

        with db_session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO consensus_history
                      (code, week_iso, snapshot_date, indicator,
                       year_2026, year_2027, year_2028, org_count,
                       min_eps_2026, max_eps_2026, industry_avg, rating_dist,
                       base_year, eps_fy1, eps_fy2, eps_fy3, min_eps_fy1, max_eps_fy1)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    -- DEC-109 Phase 1c(2026-06-02)· PK 改每日 (code, snapshot_date)·
                    -- 同日重跑幂等(week_iso 降为信息列 · 仍计算填入 · 可按周 group)
                    ON CONFLICT (code, snapshot_date) DO UPDATE SET
                      week_iso = EXCLUDED.week_iso,
                      year_2026 = EXCLUDED.year_2026,
                      year_2027 = EXCLUDED.year_2027,
                      year_2028 = EXCLUDED.year_2028,
                      org_count = EXCLUDED.org_count,
                      min_eps_2026 = EXCLUDED.min_eps_2026,
                      max_eps_2026 = EXCLUDED.max_eps_2026,
                      industry_avg = EXCLUDED.industry_avg,
                      rating_dist = EXCLUDED.rating_dist,
                      base_year = EXCLUDED.base_year,
                      eps_fy1 = EXCLUDED.eps_fy1,
                      eps_fy2 = EXCLUDED.eps_fy2,
                      eps_fy3 = EXCLUDED.eps_fy3,
                      min_eps_fy1 = EXCLUDED.min_eps_fy1,
                      max_eps_fy1 = EXCLUDED.max_eps_fy1
                    """,
                    (
                        code,
                        _iso_week(snapshot),
                        snapshot,
                        "预测年报每股收益",
                        data.get("year_2026"),
                        data.get("year_2027"),
                        data.get("year_2028"),
                        data.get("org_count", 0),
                        data.get("min_eps_2026"),
                        data.get("max_eps_2026"),
                        data.get("industry_avg"),
                        Jsonb(data["rating_dist"]) if data.get("rating_dist") else None,
                        data.get("base_year"),
                        data.get("eps_fy1"),
                        data.get("eps_fy2"),
                        data.get("eps_fy3"),
                        data.get("min_eps_fy1"),
                        data.get("max_eps_fy1"),
                    ),
                )
            conn.commit()
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"  PG consensus_history {code} write fail · {type(e).__name__}: {str(e)[:120]}"
        )
        return False


def _write_kb_history(code: str, name: str, snapshot: _dt.date, data: dict[str, Any]) -> bool:
    """写 KB knowledge-base/consensus-tracking/<code>/history.md(append 周记录)"""
    try:
        kb_dir = KB_BASE / code
        kb_dir.mkdir(parents=True, exist_ok=True)
        history_md = kb_dir / "history.md"
        _by = int(data.get("base_year") or snapshot.year)
        new_entry = (
            f"\n## {_iso_week(snapshot)} ({snapshot.isoformat()})\n\n"
            f"- {_by} 一致预期 EPS:{data.get('eps_fy1')} 元 · 覆盖 {data.get('org_count', 0)} 家\n"
            f"- {_by + 1}:{data.get('eps_fy2')} 元 · {_by + 2}:{data.get('eps_fy3')} 元\n"
            f"- 行业均值:{data.get('industry_avg')}\n"
            f"- min/max({_by}):{data.get('min_eps_fy1')} / {data.get('max_eps_fy1')}\n"
        )
        if not history_md.exists():
            header = (
                f"# {code} {name} · 一致预期 EPS 历史(DEC-056 D-3)\n\n"
                f"> 数据源:iFinD 问财一致预期(DEC-230)· "
                f"scheduler weekly routine 周日 9:00 自动写入\n"
                f"> 用途:skill-83 逆共识雷达 + Hook_201 30 天下调监控 + 月度共识 vs 实际偏差\n\n"
            )
            kb_path_bytes = (header + new_entry).encode("utf-8")
        else:
            kb_path_bytes = (history_md.read_text(encoding="utf-8") + new_entry).encode("utf-8")
        # LF 强制(feedback_skill_md_lf_only_no_crlf)
        history_md.write_bytes(kb_path_bytes)
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning(f"  KB history {code} write fail · {type(e).__name__}: {str(e)[:120]}")
        return False


#: 最新收盘价(算 forward_pe 的分子)· 只取最近一根,取不到 ⇒ forward_pe 留 NULL(不猜)
_SQL_LAST_CLOSE = """
SELECT close FROM daily_quotes
WHERE code = %s AND close IS NOT NULL
ORDER BY trade_date DESC LIMIT 1
"""


def _stocks_consensus_sets(data: dict[str, Any]) -> tuple[list[str], list[Any]]:
    """stocks 一致预期列的 SET 清单(纯函数 · W1a):相对年列总写;旧列 consensus_eps_2026 / 2027 只在该年度在本轮三年里
    (或数据没带基年 = 旧形状)时写 —— 2027 年起不问 2026 年度,旧列 2026 留原值不被写成 NULL."""
    base = data.get("base_year")
    cols: list[str] = []
    vals: list[Any] = []
    for y in (2026, 2027):
        if base is None or base <= y <= base + 2:
            cols.append(f"consensus_eps_{y}")
            vals.append(data.get(f"year_{y}"))
    if base is not None:
        for c, k in (
            ("consensus_base_year", "base_year"),
            ("consensus_eps_fy1", "eps_fy1"),
            ("consensus_eps_fy2", "eps_fy2"),
            ("consensus_eps_fy3", "eps_fy3"),
        ):
            cols.append(c)
            vals.append(data.get(k))
    return cols, vals


def _update_stocks_table(code: str, data: dict[str, Any]) -> bool:
    """同步 stocks 表 5 列(含 **forward_pe** 与 `pe_digestion_years`).

    ## 🔴 2026-09-08 治本:`forward_pe` 曾经是一列**从没写过任何值的空列**

    审计实测:`stocks` 5,898 行 **0 个非空**,而 `CLAUDE.md` 铁律 12 钦定
    「任何输出含估值 …… 便宜/贵一律用 `pe_ttm` + **forward consensus EPS**」
    ⇒ **系统钦定口径的那一列,是空的**。

    🔑 **根因不是「没人想起来写」** —— 本函数原来的 docstring 白纸黑字写着:
       「forward_pe 不在此算 · 需当前价 · **留 hook 触发时算**」。
       而 **Hook 已被 DEC-065(2026-05-09)整批砍掉**
       ⇒ 这一列被推给了一个**当时还在、后来被删掉**的载体,
         而没有任何东西会在载体消失时说一声。
       这正是铁律 43.2 的形状:**一件事靠「某处会做」保证,而那个「某处」没有机器面**。
       ⇒ 现在就在**产它的那个 routine 里**算完写掉,不留跨载体的欠条。

    ## 🔴 口径走 `src/db/consensus_forward.py`,**不是本 routine 自己那两列**

    补写这一列时撞出一件更要紧的事:**LLM 面早就有一套前瞻估值**
    (`evidence_pack._forward_valuation` · seg5 在给裁决庭看),而它用的是**另一个源** ——
    `consensus_report_rc`(券商研报明细 · 每家只取最新一篇 → 中位数 · 年份从数据日期推 ·
    带覆盖券商数),而本 routine 手里的 `consensus_eps_2026` 来自 akshare 同花顺聚合口。

    ⇒ 拿手边那两列去填 `forward_pe`,系统就会有**两个都叫「前瞻 PE」而数值不同**的东西
      —— 正是用户那句病因说明:(略)。
    🔑 治法不是在两处各写一句「注意它们不同」(那是把问题交给读的人),
      **是让两边物理上共用同一段 SQL** ⇒ 已抽到 `src/db/consensus_forward.py`,
      证据包与本处都 import 它,分裂在结构上不可能发生。

    真核对照(2026-09-08 · 与审计手算同量级):
    XXXXXX ⇒ **N×**(pe_ttm N)· XXXXXX ⇒ **N×**(N)· XXXXXX ⇒ **N×**(N)。
    (与审计里的 39.6 / 28.5 / 69.4 差在价格日:PG 最新收盘是 09-07。)

    ⚠️ EPS ≤ 0(亏损 / 转亏)**不再**在共用 SQL 里剔除(2026-10-31 · `consensus_forward` 口径第 4 条),
       `eps_fy1` 如实为负 ⇒ 本处下面 `eps_now > 0` 才算 `forward_pe`,否则 `forward_pe` 留 NULL:
       负 PE 不是「便宜」,写进去会让任何按 PE 排序的面把亏损股排在最前。
       (旧口径是「SQL 先剔亏损」:披露后全转亏的票会静默回退到旧正 EPS 去算 `forward_pe` · XXXXXX 实证。)

    本 routine 更新:
    - consensus_base_year + consensus_eps_fy1 / fy2 / fy3(相对年 · W1a)· 旧列 consensus_eps_2026 / 2027 只在该年度在本轮三年里时双写
      (同花顺口 · **不参与 forward_pe**)
    - research_coverage_count(用 org_count 占位 · 真覆盖度从 research_reports 表算)
    - **forward_pe**(2026-09-08 补 · 走共用口径 · 此前是 5,898 行全空的空列)
    - **pe_digestion_years**(依赖 forward_pe · 此前因 forward_pe 为空而恒 NULL)
    """
    try:
        from src.db.consensus_forward import forward_eps as _forward_eps
        from src.db.pool import db_session

        d = today_cn()
        with db_session() as conn:
            forward_pe: float | None = None
            eps_now = eps_next = None
            with conn.cursor() as cur:
                cur.execute(_SQL_LAST_CLOSE, (code,))
                row = cur.fetchone()
            last_close = _to_float(row[0] if isinstance(row, tuple) else (row or {}).get("close"))
            fwd = _forward_eps(conn, [code], d).get(code) or {}
            eps_now, eps_next = _to_float(fwd.get("eps_fy1")), _to_float(fwd.get("eps_fy2"))
            # 三个条件缺一即留 NULL —— 缺位不许渲染成一个数(本轮全域治的正是这件事)
            if last_close is not None and eps_now is not None and eps_now > 0:
                forward_pe = round(last_close / eps_now, 4)
            digestion = _calc_pe_digestion(forward_pe, eps_now, eps_next)
            with conn.cursor() as cur:
                # 只更新已存在的 stocks 行(不 INSERT · 防 stocks 主表完整性)
                sets, vals = _stocks_consensus_sets(data)
                cur.execute(
                    "UPDATE stocks SET "
                    + ", ".join(f"{c} = %s" for c in sets)
                    + ", research_coverage_count = %s, forward_pe = %s, pe_digestion_years = %s"
                    " WHERE code = %s",
                    (*vals, data.get("org_count", 0), forward_pe, digestion, code),
                )
            conn.commit()
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning(f"  stocks {code} update fail · {type(e).__name__}: {str(e)[:120]}")
        return False


def main(write_kb: bool = True) -> dict[str, int]:
    """主入口 · 跑全流程 · 返回统计 dict

    write_kb(DEC-109 Phase 1c 加):是否写 KB markdown 镜像。
    - True(默认 · __main__ 手跑 / 未来周度归档):写 PG + KB + stocks
    - False(每日 EOD job 用):**只写 PG 信号源 + stocks**,跳过 KB markdown
      → 治本:KB markdown 是 git tracked · 每日写 ~67 文件会让工作树天天脏(churn)·
        而 consensus_history PG 表才是 footprint 打分的真信号源(KB 是冗余人读镜像)。
    """
    logger.info(f"DEC-056 D-3 · consensus routine 启动(write_kb={write_kb})")
    targets = _list_target_stocks()
    logger.info(f"目标股票池:{len(targets)} 只")

    snapshot = today_cn()  # DEC-109 P1c · UTC+8 北京交易日(DEC-047 纪律 · 不用 OS 本地)
    stats = {"total": len(targets), "success": 0, "no_data": 0, "fail": 0}
    # DEC-230:全市场三次问财调用一次拿齐(失败直接冒泡 ⇒ job 软失败告警 · 不写半份)
    all_consensus = _fetch_consensus_all()

    for code, name in targets:
        try:
            data = dict(all_consensus[code]) if code in all_consensus else None
            if data is None:
                stats["no_data"] += 1
                continue
            # #488 · 评级分布走 research_reports 现算(一致预期截面源不供评级)
            data["rating_dist"] = _fetch_rating_dist(code, snapshot)

            ok_pg = _write_pg_consensus_history(code, snapshot, data)
            ok_kb = _write_kb_history(code, name, snapshot, data) if write_kb else True
            _update_stocks_table(code, data)  # stocks 同步失败也不阻塞 KB/PG

            if ok_pg and ok_kb:
                stats["success"] += 1
            else:
                stats["fail"] += 1
        except Exception as e:  # noqa: BLE001
            logger.warning(f"  {code} {name} routine fail · {type(e).__name__}: {str(e)[:120]}")
            stats["fail"] += 1

    logger.info(
        f"DEC-056 D-3 · 复活 routine 完成 · "
        f"total={stats['total']} success={stats['success']} "
        f"no_data={stats['no_data']} fail={stats['fail']}"
    )
    return stats


@scheduled_job(
    trigger="cron",
    operation="consensus_snapshot_daily",
    trading_day_only=True,
    hour=18,
    minute=0,
    day_of_week="mon-fri",
)
def job_consensus_snapshot_daily() -> dict[str, int]:
    """DEC-109 Phase 1c(2026-06-02 · 用户钦定每天拍)· EOD 18:00 拍 consensus EPS 快照

    治 consensus_history 双断的 writer 半边:原 main() 从没注册(全仓 0 引用 · 只手跑 1 次 ·
    真库 6 行/1 周冻结 2026-05-06)。每交易日 EOD 拍一张 → consensus_history 时序累积 →
    early_footprint_scoring(22:00)算"上修起点"revision(需 ≥2 快照 · 数周成熟 · L7)。

    为何每天不每周(用户钦定 + 真测 2026-06-02):一致预期源只返当下截面(无任何日期字段)
    → 拿时序唯一靠我们自己拍快照 · 每天拍消除我们自己的延迟(每周拍平白加最多 6 天)。
    DEC-230(2026-09-17):源由逐票 akshare 同花顺页面换 iFinD 问财全市场(三个年度三次调用)·
    PK (code, snapshot_date) 同日幂等。
    write_kb=False:每日只写 PG 信号源 + stocks(KB markdown git tracked · 每日写会让工作树天天脏)。
    """
    return main(write_kb=False)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    stats = main()
    print(f"DEC-056 KB consensus-tracking 复活 · {stats}")
