"""龙虎榜席位 → `actions` 表(席位 × 票 × 日净额 · 游资库)PG 写入

调用方:`src/fetch/tushare_lhb.py::commit_day`(2026-11-06 起 · 19:00 / 21:05 tushare `top_inst` 全市场一次调用)·
`scripts/rebuild_actions_from_lhb_inst.py`(历史重建)—— 两者都经 `seats_from_inst_rows` 从 `lhb_inst` 行派生席位(同一份)。

行为:
- 输入已按票聚好的单日榜席位 `{code: [{seat_name, buy, sell}]}`(同席位买卖两个前 5 去重已在上游做)
- 三层 seat 匹配(原名 → 别名 → 归一名严格相等)→ 找不到新建 `lhb_auto_{sha1}` → trader_id 反推 → 归因 → `actions.upsert`
  🔴 用户 2026-10-30 拍板去掉原第 3 层(略):现查 10-26~30 共 755 个营业部名 95.5% 落到「同券商那一个」
  (N XXXXXX 国新北京分公司 → 国新乌鲁木齐人民路)· 决策 4 原文不再适用;**不许换一种模糊匹配回来**,认不出就新建。

读方(2026-10-30 逐个核过):`intel_jobs._read_today_lhb_actions`(稀释度 · 按席位金额算,机构分行后 top1 占比才对)· `intel_jobs` 当日净额特征 · `china_market_traders`(游资档案)·
`actions.*` 聚合 · 均不按席位名认「机构专用」⇒ 编号不影响它们;主线游资读数走 `lhb_inst` / `hot_money_detail_ts`,不读本表。

防护(L-B3-23 历史教训沿用):
- `_is_a_share_code` 过滤可转债 / ETF / 优先股 / B 股
- `_to_float` 防 NaN / Inf
- 单股失败 → logger.warning · 跳过 · 不阻塞整批

⚠️ DEC-230(2026-09-17):原「akshare 个股列表 → 逐票东财席位详情(5 秒限频)」整段删除 ——
东财挂时席位全空、actions=0 静默(旧 `SILENT GAP DETECTED` 告警治的就是它)。2026-11-06 起 tushare `top_inst` 一次返全市场双侧席位。
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import math
from typing import Any, cast

import psycopg

from src.core.logging import get_logger
from src.db import actions as actions_db
from src.db import stocks as stocks_db
from src.db.lhb_pg import is_three_day_reason, merge_seat_amounts, seat_key
from src.db.pool import db_session, transactional

logger = get_logger("db")


# ---------- 共享 helpers(沿用 L-B3-23 历史教训)----------


def _to_float(v: Any) -> float | None:
    """L-B3-23 修复(2026-04-28)· 防 AKShare LHB 给 NaN/Inf 写入 PG numeric NaN"""
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _is_a_share_code(code: str) -> bool:
    """是否 A 股代码(过滤可转债 / ETF / 优先股 / B 股 · L-B3-23 修复 NaN 主因)

    ⚠️ A22-P1-1(2026-07-23 FIX-4):加 '92'(北交所新号段 · 2025-10-09 存量全切换)。
    旧白名单无 '92' → daily_quotes tushare 兜底 + LHB 写链把 920xxx 全拒 → 920 宇宙 0 行 ·
    R1 北交所白名单(DEC-166 E3 LIKE '92%')INNER JOIN daily_quotes 永远 join 不上 =
    北交所机会系统性漏(哲学 7)。900 沪B 不在表内仍拒(92 ≠ 90 · B 股不放行)。
    """
    if not code or len(code) != 6 or not code.isdigit():
        return False
    prefix2 = code[:2]
    return prefix2 in (
        "00",  # 深证主板
        "30",  # 创业板
        "60",  # 沪市主板
        "68",  # 科创板
        "83",
        "87",
        "88",  # 北交所(旧号段)
        "92",  # 北交所(920 新号段 · A22-P1-1 · 2026-07-23)
        "43",  # 精选层
    )


def seats_from_inst_rows(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """`lhb_inst` 行 → `{code: [{seat_name, buy, sell}]}`(纯函数 · 单日榜 · 只收 A 股).

    写入(`tushare_lhb.commit_day`)与历史重建(`scripts/rebuild_actions_from_lhb_inst.py`)同一份:
    窗口累计榜(`is_three_day_reason`)不进「席位 × 日」净额(三天累计额混进来就是重复计);
    同席位买卖两榜去重不相加、「机构专用」多家按金额编号(`merge_seat_amounts` · 用户 2026-10-30)。
    """
    from collections import defaultdict

    by: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for r in rows:
        if is_three_day_reason(r.get("reason")):
            continue
        code = str(r.get("code") or "")
        name = str(r.get("exalter") or "").strip()
        if not name or not _is_a_share_code(code):
            continue
        by[code].append((name, _to_float(r.get("buy")) or 0.0, _to_float(r.get("sell")) or 0.0))
    return {c: merge_seat_amounts(v) for c, v in by.items()}


def _trade_date_from(v: Any) -> _dt.date | None:
    """LhbRow.date 字段(ISO 字符串 / date / datetime)→ date"""
    if isinstance(v, _dt.date) and not isinstance(v, _dt.datetime):
        return v
    if isinstance(v, _dt.datetime):
        return v.date()
    if isinstance(v, str):
        try:
            return _dt.date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


# ---------- seat 匹配 + 新建 ----------


def load_seat_key_index(conn: psycopg.Connection[Any]) -> dict[str, tuple[str, bool]]:
    """{归一席位名: (seat_id, is_gathering_place)} · 一批写入取一次(`seat_key` 是 Python 正则 · 不在 SQL 里算).

    同一归一名多个 seat:只有一个挂了 trader ⇒ 认它;其余情况**不入索引**(认不准就走新建,不猜)。
    """
    with conn.execute(
        "SELECT seat_id, seat_name, is_gathering_place, primary_trader_id FROM seats"
    ) as cur:
        rows = [cast(dict, r) for r in cur.fetchall()]
    by_key: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        k = seat_key(r.get("seat_name"))
        if k:
            by_key.setdefault(k, []).append(r)
    out: dict[str, tuple[str, bool]] = {}
    for k, group in by_key.items():
        pick = group if len(group) == 1 else [r for r in group if r.get("primary_trader_id")]
        if len(pick) == 1:
            out[k] = (str(pick[0]["seat_id"]), bool(pick[0]["is_gathering_place"]))
    return out


def match_seat_to_seat_id(
    conn: psycopg.Connection[Any],
    seat_name: str,
    key_index: dict[str, tuple[str, bool]] | None = None,
) -> tuple[str | None, bool]:
    """三层**严格**匹配 LHB 营业部名 → seats.seat_id.

    层 1:exact seat_name
    层 2:aliases ARRAY @> ARRAY[seat_name]
    层 3:`lhb_pg.seat_key` 归一后严格相等(`key_index` · 全称「中信证券股份有限公司上海溧阳路证券营业部」= 花名册「中信证券上海溧阳路营业部」·
         不传索引就没有这一层)—— 现查 @2026-10-30:近 30 日 1,687 个席位名原名命中只 45 个,花名册带 trader 的短名全靠这一层才认得出

    🔴 用户 2026-10-30 拍板去掉前 8 字 ILIKE + LIMIT 1(95.5% 错配)· 返回 (seat_id, is_gathering_place) · 找不到返 (None, False)
    """
    if not seat_name:
        return (None, False)
    with conn.execute(
        "SELECT seat_id, is_gathering_place FROM seats WHERE seat_name = %s",
        (seat_name,),
    ) as cur:
        row = cur.fetchone()
        if row:
            d = cast(dict, row)
            return (str(d["seat_id"]), bool(d["is_gathering_place"]))
    with conn.execute(
        "SELECT seat_id, is_gathering_place FROM seats WHERE %s = ANY(aliases)",
        (seat_name,),
    ) as cur:
        row = cur.fetchone()
        if row:
            d = cast(dict, row)
            return (str(d["seat_id"]), bool(d["is_gathering_place"]))
    if key_index:
        hit = key_index.get(seat_key(seat_name))
        if hit is not None:
            return hit
    return (None, False)


@transactional(operation="lhb_writer_create_unknown_seat")
def create_unknown_seat(conn: psycopg.Connection[Any], seat_name: str) -> str:
    """找不到的 LHB 营业部 → 新建 seat_code='lhb_auto_'+sha1[:12](决策 4 钦定)"""
    sha1 = hashlib.sha1(seat_name.encode("utf-8"), usedforsecurity=False).hexdigest()[:12]
    seat_code = f"lhb_auto_{sha1}"
    with conn.execute(
        """
        INSERT INTO seats (seat_name, seat_code)
        VALUES (%s, %s)
        ON CONFLICT (seat_code) DO UPDATE SET seat_name = EXCLUDED.seat_name
        RETURNING seat_id
        """,
        (seat_name, seat_code),
    ) as cur:
        row = cur.fetchone()
        if row is None:
            raise RuntimeError(f"create_unknown_seat · INSERT 未返回 seat_id · {seat_name}")
        return str(cast(dict, row)["seat_id"])


def resolve_trader_id(conn: psycopg.Connection[Any], seat_id: str) -> str | None:
    """seat_id 反推 trader_id(决策 9 归因依赖)

    路径 1:seats.primary_trader_id(institution tier seat 直接关联)
    路径 2:traders.primary_seat_id = seat_id(trader 主席位)
    """
    with conn.execute(
        "SELECT primary_trader_id FROM seats WHERE seat_id = %s",
        (seat_id,),
    ) as cur:
        row = cur.fetchone()
        if row:
            tid = cast(dict, row).get("primary_trader_id")
            if tid:
                return str(tid)
    with conn.execute(
        "SELECT trader_id FROM traders WHERE primary_seat_id = %s LIMIT 1",
        (seat_id,),
    ) as cur:
        row = cur.fetchone()
        if row:
            return str(cast(dict, row)["trader_id"])
    return None


# ---------- 主写入函数 ----------


def write_seat_actions(
    trade_date: _dt.date,
    seats_by_code: dict[str, list[dict[str, Any]]],
    *,
    force_overwrite: bool = False,
    name_lookup: dict[str, str] | None = None,
    prune: bool = False,
) -> dict[str, int]:
    """单日榜席位 → `actions`(幂等 · `force_overwrite` 同日重跑以新值覆盖).

    `prune=True`:写完后删掉当日**不在本批席位里**的行 —— 整日按 iFinD 口径重写时用
    (旧源的三日榜累计额当日行、同名席位异写等残留;`actions` 无外键被引用,T+N 收益由 16:00 回填重算)。

    Args:
        trade_date: 上榜日
        seats_by_code: `{code: [{seat_name, buy, sell}]}`(元)
        force_overwrite: ON CONFLICT DO UPDATE(默认 False = DO NOTHING)
        name_lookup: `{code: 简称}` 给 `stocks.ensure_exists` 用

    Returns:
        {actions, codes, skipped_non_a_share, failed, seats_created}
    """
    name_lookup = name_lookup or {}
    total_actions = failed = seats_created = skipped_non_a_share = 0
    codes = 0
    written: list[tuple[str, str]] = []
    with db_session() as conn:
        key_index = load_seat_key_index(conn)
    for code, seats in seats_by_code.items():
        if not _is_a_share_code(code):
            skipped_non_a_share += 1
            continue
        codes += 1
        try:
            stocks_db.ensure_exists(code, name=name_lookup.get(code, code))
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"lhb_writer · ensure_exists({code}) 失败 · {type(e).__name__}: {e!s:.150}"
            )
            failed += 1
            continue
        for seat in seats:
            seat_name = str(seat.get("seat_name") or "").strip()
            if not seat_name:
                continue
            buy = _to_float(seat.get("buy")) or 0.0
            sell = _to_float(seat.get("sell")) or 0.0
            try:
                with db_session() as conn:
                    seat_id, is_gathering = match_seat_to_seat_id(conn, seat_name, key_index)
                if seat_id is None:
                    seat_id = create_unknown_seat(seat_name)
                    is_gathering = False
                    seats_created += 1
                    key_index[seat_key(seat_name)] = (str(seat_id), False)
                with db_session() as conn:
                    trader_id = resolve_trader_id(conn, seat_id)
                attribution = actions_db.classify_attribution(
                    trader_id=trader_id, is_gathering_place=is_gathering
                )
                actions_db.upsert(
                    trade_date=trade_date,
                    stock_code=code,
                    seat_id=seat_id,
                    net_amount=buy - sell,
                    buy_amount=buy if buy > 0 else None,
                    sell_amount=sell if sell > 0 else None,
                    trader_id=trader_id,
                    attribution_type=attribution,
                    theme=None,
                    cohort_seat_ids=[],
                    t1_return=None,  # 当天拉不到 t1 · refresh_tn_returns 异步回填
                    t5_return=None,
                    force_overwrite=force_overwrite,
                )
                total_actions += 1
                written.append((code, str(seat_id)))
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    f"lhb_writer · actions.upsert 失败 · {trade_date} {code} {seat_name[:20]} · "
                    f"{type(e).__name__}: {e!s:.150}"
                )
                failed += 1
    pruned = 0
    if prune and written and not failed:
        with db_session() as conn:
            cur = conn.execute(
                "DELETE FROM actions WHERE trade_date = %s AND (stock_code, seat_id::text) NOT IN "
                "(SELECT c, s FROM unnest(%s::text[], %s::text[]) AS t(c, s))",
                (trade_date, [c for c, _ in written], [s_ for _, s_ in written]),
            )
            pruned = max(cur.rowcount or 0, 0)
    result = {
        "actions": total_actions,
        "codes": codes,
        "skipped_non_a_share": skipped_non_a_share,
        "failed": failed,
        "seats_created": seats_created,
        "pruned": pruned,
    }
    logger.info(f"lhb_writer · trade_date={trade_date} {result}")
    return result


__all__ = [
    "create_unknown_seat",
    "load_seat_key_index",
    "match_seat_to_seat_id",
    "resolve_trader_id",
    "write_seat_actions",
]
