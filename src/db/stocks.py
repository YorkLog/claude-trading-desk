"""stocks 表 PG 访问层(B-3 第 3 批 · 0001 migration ship · 本批 helper 补)

模块定位:
- seed_stocks_basic.py 主入口(全 A 股 ~5500 行 · ak.stock_zh_a_spot_em)
- seed_actions_lhb_90d.py 调 ensure_exists(code, name)前置 · 防 actions FK 失败
- seed_user_real.py 录用户 10 股元数据
- src/db/actions.py / decisions.py 的 LEFT JOIN stocks 数据源
- 跟 src/db/holdings.py / candidate_pool.py / traders.py 范式一致

设计取舍(防"凭感觉" · 防"提前抽象"):
- 单表 stocks(0001 ship · 本模块仅 helper · 不动 schema)
- ensure_exists 自动算 market/board(基于 code 前缀)· LHB seed FK 前置
- 红线 2 不抽象 · 直接 INSERT/UPDATE · 无 ORM 层

红线落实:
- 红线 9 · 数据 0 helper 返 None / [] · 不抛 · 不写时段判断
- 红线 7 · 无 anthropic / openai · 纯 SQL
"""

from __future__ import annotations

import datetime as _dt
from typing import Any, cast

import psycopg

from src.core.logging import get_logger
from src.db.pool import db_session, transactional

logger = get_logger("db")


# === enum 取值(0001 钦定 · 改需 RFC)===
VALID_MARKETS_V1: tuple[str, ...] = ("SH", "SZ", "BJ", "HK", "US")
VALID_BOARDS_V1: tuple[str, ...] = ("main", "chinext", "star", "bj")


# ---------- 共享 helpers ----------


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _row_to_stock(row: dict) -> dict[str, Any]:
    """stocks 表一行 → dict"""
    return {
        "code": str(row.get("code") or ""),
        "name": str(row.get("name") or ""),
        "market": str(row.get("market") or ""),
        "board": str(row.get("board") or ""),
        "industry": str(row.get("industry") or "") or None,
        "market_cap_bn": _to_float(row.get("market_cap_bn")),
        "list_date": row.get("list_date"),
        "delist_date": row.get("delist_date"),
        "updated_at": row.get("updated_at"),
    }


def infer_market_board(code: str) -> tuple[str, str]:
    """从 6 位 A 股代码推断 (market, board)

    - 60xxxx → (SH, main)
    - 688xxx → (SH, star)
    - 689xxx → (SH, star · CDR)
    - 000xxx / 001xxx / 002xxx / 003xxx → (SZ, main)
    - 30xxxx → (SZ, chinext)
    - 8xxxxx / 43xxxx / 92xxxx → (BJ, bj)

    其他 code → 默认 (SH, main)(防越界)· 调用方应单测覆盖
    """
    if not code:
        return ("SH", "main")
    raw = code.strip().upper()
    for prefix in ("SH.", "SZ.", "BJ.", "SHSE.", "SZSE.", "BJSE."):
        if raw.startswith(prefix):
            raw = raw[len(prefix) :]
            break
    for prefix in ("SH", "SZ", "BJ"):
        if raw.startswith(prefix) and len(raw) > 2 and raw[2:].isdigit():
            raw = raw[2:]
            break
    if not raw.isdigit() or len(raw) != 6:
        return ("SH", "main")
    if raw.startswith(("688", "689")):
        return ("SH", "star")
    if raw.startswith("60"):
        return ("SH", "main")
    if raw.startswith("30"):
        return ("SZ", "chinext")
    if raw.startswith(("000", "001", "002", "003")):
        return ("SZ", "main")
    if raw.startswith(("8", "43", "92")):
        return ("BJ", "bj")
    # 无法判定 · 默认沪主板
    return ("SH", "main")


def normalize_a_share_code(code: str) -> str:
    """剥前缀 · 返回 6 位数字 code · 失败抛"""
    if not code:
        raise ValueError("code 不允许空")
    raw = code.strip().upper()
    for prefix in ("SH.", "SZ.", "BJ.", "SHSE.", "SZSE.", "BJSE."):
        if raw.startswith(prefix):
            raw = raw[len(prefix) :]
            break
    for prefix in ("SH", "SZ", "BJ"):
        if raw.startswith(prefix) and len(raw) > 2 and raw[2:].isdigit():
            raw = raw[2:]
            break
    if not raw.isdigit() or len(raw) != 6:
        raise ValueError(f"无法从 {code!r} 解析 6 位 A 股代码 · 得到 {raw!r}")
    return raw


# ---------- 只读查询 ----------


def get(code: str) -> dict[str, Any] | None:
    """单股查询 · None = 不存在"""
    if not code:
        return None
    try:
        with (
            db_session() as conn,
            conn.execute("SELECT * FROM stocks WHERE code = %s", (code,)) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            return _row_to_stock(cast(dict, row))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"stocks.get({code}) failed · {type(e).__name__}: {e}")
        return None


def list_by_industry(industry: str) -> list[dict[str, Any]]:
    """给 Skill 38 同行业对照查询 · 红线 9 数据 0 返 []"""
    if not industry:
        return []
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT * FROM stocks WHERE industry = %s AND delist_date IS NULL "
                "ORDER BY market_cap_bn DESC NULLS LAST",
                (industry,),
            ) as cur,
        ):
            return [_row_to_stock(cast(dict, r)) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"stocks.list_by_industry({industry}) failed · {type(e).__name__}: {e}")
        return []


def count_total() -> int:
    """stocks 总数(给 seed_stocks_basic dry-run 用)"""
    try:
        with (
            db_session() as conn,
            conn.execute("SELECT COUNT(*) AS n FROM stocks") as cur,
        ):
            row = cur.fetchone()
            return int(cast(dict, row).get("n") or 0) if row else 0
    except Exception as e:  # noqa: BLE001
        logger.warning(f"stocks.count_total failed · {type(e).__name__}: {e}")
        return 0


# ---------- 写入 ----------


@transactional(operation="stocks_upsert")
def upsert(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    name: str,
    market: str | None = None,
    board: str | None = None,
    industry: str | None = None,
    market_cap_bn: float | None = None,
    list_date: _dt.date | None = None,
    delist_date: _dt.date | None = None,
) -> None:
    """seed_stocks_basic 主入口 · UPSERT stocks

    market/board 不给 → 自动 infer_market_board(code)
    幂等:ON CONFLICT (code) DO UPDATE 覆盖 name/industry/market_cap_bn(seed 重跑安全)
    """
    if not code or not name:
        raise ValueError(f"code/name 不允许空 · got code={code!r} name={name!r}")
    if market is None or board is None:
        inferred_market, inferred_board = infer_market_board(code)
        market = market or inferred_market
        board = board or inferred_board
    if market not in VALID_MARKETS_V1:
        raise ValueError(f"market 必须 in {VALID_MARKETS_V1} · got {market!r}")
    if board not in VALID_BOARDS_V1:
        raise ValueError(f"board 必须 in {VALID_BOARDS_V1} · got {board!r}")

    sql = """
        INSERT INTO stocks (code, name, market, board, industry, market_cap_bn,
                            list_date, delist_date)
        VALUES (%(code)s, %(name)s, %(market)s, %(board)s, %(industry)s, %(mcap)s,
                %(list_date)s, %(delist_date)s)
        ON CONFLICT (code) DO UPDATE SET
            name = EXCLUDED.name,
            market = EXCLUDED.market,
            board = EXCLUDED.board,
            industry = COALESCE(EXCLUDED.industry, stocks.industry),
            market_cap_bn = COALESCE(EXCLUDED.market_cap_bn, stocks.market_cap_bn),
            list_date = COALESCE(EXCLUDED.list_date, stocks.list_date),
            delist_date = COALESCE(EXCLUDED.delist_date, stocks.delist_date),
            updated_at = now()
    """
    conn.execute(
        sql,
        {
            "code": code,
            "name": name,
            "market": market,
            "board": board,
            "industry": industry,
            "mcap": market_cap_bn,
            "list_date": list_date,
            "delist_date": delist_date,
        },
    )


_SQL_PROFILE_IDENTITY = """
SELECT s.code, s.name, s.list_date, s.delist_date, p.listing_date, p.industry AS profile_industry,
       p.company_name
FROM stocks s LEFT JOIN company_profile p ON p.code = s.code
WHERE s.code = %(code)s
"""
_SQL_PROFILE_BASIC = """
SELECT trade_date, close, total_share, float_share, total_mv_yi, circ_mv_yi
FROM daily_basic_daily WHERE code = %(code)s ORDER BY trade_date DESC LIMIT 1
"""


def profile_facts(code: str) -> dict[str, Any] | None:
    """公司档案的 PG 事实(`get_company_profile` 主路 · 2026-09-17 · DEC-216 付费源为主).

    `stocks` 无该码 ⇒ None。字段与 `get_company_profile` 返回同形(市值元 · 股本股),另带 `field_sources`:
    - identity(name / listing_date / industry):`stocks` + `company_profile`;industry 取**申万 L3**
      (`src.core.industry.resolve` · 系统行业轴唯一出口),无申万归属才退 `company_profile.industry`;
    - shares_mcap(latest_price / 股本 / 市值):`daily_basic_daily` 最近一行(**收盘口径** · 带 as_of);
    - main_business:`main_business_segment` 最近报告期 · 剔结构性小计(`is_subtotal`)· 收入降序前 5。
    缺哪组就不填哪组(调用方据此只为缺的那组调应急源)。
    """
    from src.core.industry import resolve
    from src.db.main_business import query_main_business_segment, rank_latest_segments

    c = normalize_a_share_code(code)
    with db_session() as conn:
        ident = conn.execute(_SQL_PROFILE_IDENTITY, {"code": c}).fetchone()
        if ident is None:
            return None
        idd = dict(ident)
        basic = conn.execute(_SQL_PROFILE_BASIC, {"code": c}).fetchone()
    out: dict[str, Any] = {"code": c, "field_sources": {}}
    tag = resolve([c]).get(c)
    listing = idd.get("list_date") or idd.get("listing_date")
    out.update(
        {
            "name": str(idd.get("name") or ""),
            "listing_date": str(listing)[:10] if listing is not None else "",
            "industry": (tag.primary if tag is not None and tag.known else None)
            or str(idd.get("profile_industry") or ""),
            "industry_basis": (tag.basis if tag is not None and tag.known else "company_profile"),
            "delisted": idd.get("delist_date") is not None,
        }
    )
    out["field_sources"]["identity"] = "pg_stocks+sw_industry"
    if basic is not None:
        b = dict(basic)
        tmv, cmv = _to_float(b.get("total_mv_yi")), _to_float(b.get("circ_mv_yi"))
        out.update(
            {
                "latest_price": _to_float(b.get("close")),
                "total_shares": _to_float(b.get("total_share")),
                "circulating_shares": _to_float(b.get("float_share")),
                "total_mcap": tmv * 1e8 if tmv is not None else None,
                "circulating_mcap": cmv * 1e8 if cmv is not None else None,
            }
        )
        out["field_sources"]["shares_mcap"] = f"pg_daily_basic@{b.get('trade_date')}(收盘口径)"
    latest, cur = rank_latest_segments(query_main_business_segment(c, limit=200))
    if cur:
        out["main_business"] = [
            {
                "product": str(r.get("bz_item") or ""),
                "category": "按产品"
                if str(r.get("bz_code") or "") == "P"
                else str(r.get("bz_code") or ""),
                "revenue": _to_float(r.get("bz_sales")),
                "revenue_pct": r.get("revenue_pct"),
                "cost": _to_float(r.get("bz_cost")),
                "gross_profit": _to_float(r.get("bz_profit")),
                "gross_margin": r.get("gross_margin_pct"),
            }
            for r in cur[:5]
        ]
        out["report_date"] = latest
        out["field_sources"]["main_business"] = f"pg_main_business_segment@{latest}(剔小计)"
    return out


@transactional(operation="stocks_refresh_names")
def refresh_names_bulk(conn: psycopg.Connection[Any], pairs: list[tuple[str, str]]) -> int:
    """⚠️ D-02 修(2026-06-16 审计)· 批量刷新 stocks.name(只动已存在行且 name 真有变化的)

    治本:stocks.name 无每日刷新(0427 seed 后周 ETL 不碰 name · 真查 5213 只 updated_at 全 = seed 日)
    → *ST 戴帽/摘帽 / 重组改名后 stale → record_decision 闸门12 exact `input.stock_name != stocks.name`
    误拒合法决策(LLM 传 live 真名 vs stale stocks.name)→ 该标的三轨决策全失败 + lineage 断。
    只 UPDATE 已存在 code 且 name 真有变化的行(IS DISTINCT FROM)· 不碰 industry/mcap/board · 新 IPO
    未入表的不在此(由 seed/ensure_exists 负责 · 闸门12 对未入表 code skip)。返回真实改名行数。
    重大变更需用户当场拍板 · 详见 docs/FULL_SYSTEM_AUDIT_2026-06-16_REPORT.md(D-02)
    """
    if not pairs:
        return 0
    with conn.cursor() as cur:
        cur.executemany(
            "UPDATE stocks SET name = %s, updated_at = now() "
            "WHERE code = %s AND name IS DISTINCT FROM %s",
            [(name, code, name) for code, name in pairs if code and name],
        )
        return max(cur.rowcount, 0)


@transactional(operation="stocks_ensure_exists")
def ensure_exists(
    conn: psycopg.Connection[Any],
    code: str,
    name: str | None = None,
) -> None:
    """LHB seed 前置 · 若 code 不存在 stocks · INSERT 占位行(name 默认 = code)

    用于 actions/decisions FK 前置 · 防 LHB 拉到的新股没在 stocks 时 FK 失败
    seed_stocks_basic 后台跑完后 stocks.upsert 会 UPDATE 完整 industry/market_cap

    幂等:ON CONFLICT DO NOTHING(已存在不动 · 防覆盖完整数据)
    """
    if not code:
        raise ValueError("code 不允许空")
    market, board = infer_market_board(code)
    sql = """
        INSERT INTO stocks (code, name, market, board)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (code) DO NOTHING
    """
    conn.execute(sql, (code, name or code, market, board))


__all__ = [
    "VALID_BOARDS_V1",
    "VALID_MARKETS_V1",
    "_row_to_stock",
    "count_total",
    "ensure_exists",
    "get",
    "infer_market_board",
    "list_by_industry",
    "normalize_a_share_code",
    "upsert",
]
