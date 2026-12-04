"""china-market-mcp 游资 6 工具(A-7 阶段 2-2 · DEC-013 · Round 2 D3)

数据源:PG 表 `traders` / `seats` / `actions` / `stocks` / `daily_quotes`(A-3 已建)。

A-7 阶段定位:**接口骨架完整 + SQL 真跑** · B-3 接入数据零改动:
- 表为空时:返回 `[]` 或 None(对齐 adapter Protocol "停牌返回空 list" 范式)
- 表有数据时:SQL 已写好直接返回真数据
- 反偷懒 · 不返回伪数据 · 不 silent fallback

6 工具(对齐 DEC-013 完整签名):

1. get_trader_profile(trader_id) → dict | None · 完整 12 维画像
2. get_trader_recent_actions(trader_id, days=30) → list[dict] · 近 N 天 + T+N
3. get_cohort_history(seat_ids: list[str]) → list[dict] · 共现统计
4. query_actions_by_scenario(...) → dict · 动作 list + sample_size + win_rate
5. get_top_tier_list() → list[dict] · status=active 超一线
6. classify_stage(code, date) → str · 连板阶段(first_board/second_board/high_bar/busted/other)

错误处理:DataSourceError → MCPServerError → FastMCP ToolError。
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, cast

from mcp.server.fastmcp import FastMCP

from src.core.exceptions import DataSourceError
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.fetch.code_normalize import extract_raw_code
from src.mcp_servers._code_param import Code
from src.mcp_shared import wrap_data_source_error

logger = get_logger("mcp")


# ---------- 共享 helpers ----------


def _to_str(v: Any) -> str:
    """UUID / None → str · None 返回空串"""
    return str(v) if v is not None else ""


def _to_iso_date(v: Any) -> str:
    if isinstance(v, date):
        return v.isoformat()
    if v is None:
        return ""
    return str(v)[:10]


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _row_to_trader(row: dict) -> dict[str, Any]:
    """traders 表一行 → MCP 工具返回 dict · 12 维画像在 profile JSONB 里"""
    return {
        "trader_id": _to_str(row.get("trader_id")),
        "name": str(row.get("name") or ""),
        "tier": str(row.get("tier") or ""),
        "status": str(row.get("status") or ""),
        "primary_seat_id": _to_str(row.get("primary_seat_id")),
        "primary_seat_name": str(row.get("primary_seat_name") or ""),
        "primary_seat_code": str(row.get("primary_seat_code") or ""),
        "profile": row.get("profile") or {},  # JSONB 已 dict
        "created_at": (
            row["created_at"].isoformat() if row.get("created_at") is not None else None
        ),
        "updated_at": (
            row["updated_at"].isoformat() if row.get("updated_at") is not None else None
        ),
    }


def _row_to_action(row: dict) -> dict[str, Any]:
    """actions 表一行 → MCP 工具返回 dict"""
    return {
        "action_id": _to_str(row.get("action_id")),
        "trade_date": _to_iso_date(row.get("trade_date")),
        "seat_id": _to_str(row.get("seat_id")),
        "stock_code": str(row.get("stock_code") or ""),
        "stock_name": str(row.get("stock_name") or ""),
        "net_amount": _to_float(row.get("net_amount")),
        "buy_amount": _to_float(row.get("buy_amount")),
        "sell_amount": _to_float(row.get("sell_amount")),
        "trader_id": _to_str(row.get("trader_id")),
        "attribution_type": str(row.get("attribution_type") or ""),
        "stage": str(row.get("stage") or ""),
        "theme": str(row.get("theme") or ""),
        "cohort_seat_ids": [_to_str(x) for x in (row.get("cohort_seat_ids") or [])],
        "t1_return": _to_float(row.get("t1_return")),
        "t5_return": _to_float(row.get("t5_return")),
        "t20_return": _to_float(row.get("t20_return")),
        "t1_status": str(row.get("t1_status") or ""),
        "t5_status": str(row.get("t5_status") or ""),
        "t20_status": str(row.get("t20_status") or ""),
    }


_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
#: 席位名解析不到时最多给几个候选名
SEAT_CANDIDATES_MAX = 5


def split_seat_inputs(items: list[str]) -> tuple[list[str], list[str]]:
    """把 `seat_ids` 入参分成 UUID 与「席位名 / 席位码」两组(纯函数 · 去空白 · 保序去重)."""
    ids: list[str] = []
    names: list[str] = []
    for x in items:
        t = str(x or "").strip()
        if not t:
            continue
        bucket = ids if _UUID_RE.match(t) else names
        if t not in bucket:
            bucket.append(t)
    return ids, names


def resolve_seat_names(
    conn: Any, names: list[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """席位名 / 席位码 / 别名 → seat_id(W1b 2026-11-23 · inventory/B2 §13:原来只收 UUID 而没有解析工具).

    精确(名 · 码 · 别名)命中一个 ⇒ 解析成功(`match` 记哪一种);精确没有 ⇒ 名里含这串字的席位:恰一个 ⇒ 成功但
    `match='partial'`(读方知道是按包含认的);多个 ⇒ 解析不到 `missing='unknown'` + 候选;一个都没有 ⇒
    `missing='not_collected'`(席位表里没有这个名字)+ 候选 []。
    """
    resolved: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    for nm in names:
        cur = conn.execute(
            "SELECT seat_id, seat_name, seat_code, "
            "CASE WHEN seat_name = %(n)s THEN 'name' WHEN seat_code = %(n)s THEN 'code' ELSE 'alias' END AS how "
            "FROM seats WHERE seat_name = %(n)s OR seat_code = %(n)s OR %(n)s = ANY(aliases) "
            "ORDER BY seat_name LIMIT %(k)s",
            {"n": nm, "k": SEAT_CANDIDATES_MAX + 1},
        )
        exact = [cast(dict, r) for r in cur.fetchall()]
        if len(exact) == 1:
            r = exact[0]
            resolved.append(
                {
                    "input": nm,
                    "seat_id": _to_str(r.get("seat_id")),
                    "seat_name": str(r.get("seat_name") or ""),
                    "match": str(r.get("how") or "name"),
                }
            )
            continue
        cands = exact
        if not cands:
            cur = conn.execute(
                "SELECT seat_id, seat_name, seat_code FROM seats WHERE position(%(n)s in seat_name) > 0 "
                "ORDER BY length(seat_name), seat_name LIMIT %(k)s",
                {"n": nm, "k": SEAT_CANDIDATES_MAX + 1},
            )
            cands = [cast(dict, r) for r in cur.fetchall()]
            if len(cands) == 1:
                r = cands[0]
                resolved.append(
                    {
                        "input": nm,
                        "seat_id": _to_str(r.get("seat_id")),
                        "seat_name": str(r.get("seat_name") or ""),
                        "match": "partial",
                    }
                )
                continue
        unresolved.append(
            {
                "input": nm,
                "missing": "unknown" if cands else "not_collected",
                "candidates": [
                    {
                        "seat_id": _to_str(r.get("seat_id")),
                        "seat_name": str(r.get("seat_name") or ""),
                    }
                    for r in cands[:SEAT_CANDIDATES_MAX]
                ],
            }
        )
    return resolved, unresolved


def merge_seat_ids(
    ids: list[str], resolved: list[dict[str, Any]]
) -> tuple[list[str], list[dict[str, Any]]]:
    """UUID 入参 ∪ 名字解析出的 seat_id(保序去重)+ 落到同一席位的输入分组(纯函数 · 回修 11)."""
    inputs_by_id: dict[str, list[str]] = {i: [i] for i in ids}
    names_by_id: dict[str, str] = {}
    for r in resolved:
        sid = str(r["seat_id"])
        inputs_by_id.setdefault(sid, []).append(str(r["input"]))
        names_by_id.setdefault(sid, str(r.get("seat_name") or ""))
    merged = list(inputs_by_id)
    same = [
        {"seat_id": sid, "seat_name": names_by_id.get(sid, ""), "inputs": ins}
        for sid, ins in inputs_by_id.items()
        if len(ins) > 1
    ]
    return merged, same


# ---------- 6 工具实现 ----------


def register_trader_tools(server: FastMCP) -> None:
    """给 china-market-mcp server 注册游资 6 工具(阶段 2-2)"""

    @server.tool(
        name="get_trader_profile",
        description=(
            "获取游资完整 12 维画像(超一线 7 人 · 一线 28 人 · 机构 10 人 · 二线活跃池 10-20 人)。"
            " trader_id 是 UUID 字符串(可从 get_top_tier_list / query_actions_by_scenario 取)。"
            " 返回 dict 含 name / tier / status / 12 维 profile JSONB · 不存在返回 None。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="get_trader_profile")
    def get_trader_profile(trader_id: str) -> dict[str, Any] | None:
        if not trader_id or not trader_id.strip():
            raise DataSourceError(
                component="mcp/china-market",
                operation="get_trader_profile",
                root_cause="trader_id 不能为空",
            )
        sql = """
            SELECT
                t.trader_id, t.name, t.tier, t.status, t.profile,
                t.primary_seat_id, t.created_at, t.updated_at,
                s.seat_name AS primary_seat_name,
                s.seat_code AS primary_seat_code
            FROM traders t
            LEFT JOIN seats s ON t.primary_seat_id = s.seat_id
            WHERE t.trader_id = %s
        """
        with db_session() as conn, conn.execute(sql, (trader_id,)) as cur:
            row = cur.fetchone()
        if row is None:
            logger.info(f"get_trader_profile · trader_id={trader_id} 不存在 · 返回 None")
            return None
        return _row_to_trader(cast(dict, row))

    @server.tool(
        name="get_trader_recent_actions",
        description=(
            "查询游资近 N 天 Action 记录(含 T+1/T+5/T+20 回填)。"
            " trader_id UUID · days 默认 30 · 上限 365。"
            " 返回 list[dict] 按 trade_date 降序。空记录返回 []。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="get_trader_recent_actions")
    def get_trader_recent_actions(trader_id: str, days: int = 30) -> list[dict[str, Any]]:
        if not trader_id or not trader_id.strip():
            raise DataSourceError(
                component="mcp/china-market",
                operation="get_trader_recent_actions",
                root_cause="trader_id 不能为空",
            )
        days = max(1, min(int(days), 365))
        cutoff = today_cn() - timedelta(days=days)
        sql = """
            SELECT
                a.action_id, a.trade_date, a.seat_id, a.stock_code,
                a.net_amount, a.buy_amount, a.sell_amount, a.trader_id,
                a.attribution_type, a.stage, a.theme, a.cohort_seat_ids,
                a.t1_return, a.t5_return, a.t20_return,
                a.t1_status, a.t5_status, a.t20_status,
                st.name AS stock_name
            FROM actions a
            LEFT JOIN stocks st ON a.stock_code = st.code
            WHERE a.trader_id = %s AND a.trade_date >= %s
            ORDER BY a.trade_date DESC
        """
        with db_session() as conn, conn.execute(sql, (trader_id, cutoff)) as cur:
            rows = cur.fetchall()
        return [_row_to_action(cast(dict, r)) for r in rows]

    @server.tool(
        name="get_cohort_history",
        description=(
            "席位共现历史(找给定 seat_ids 在过去 N 天里共同出现在同一只股票的次数)。"
            " seat_ids 长度 ≥ 2 · days 默认 90 · 上限 365。"
            " 返回 list[dict] 含 trade_date / stock_code / cohort_count(共现席位数)/ stock_name。"
            " 🔴 W1b(2026-11-23):`seat_ids` 每项可以是席位 UUID,也可以是**席位名 / 席位码 / 别名**(内部按 seats 表解析)。"
            "传了名字 ⇒ 返回的第 0 行是说明行 `_row_kind='seat_resolution'`:`resolved`(input · seat_id · seat_name · "
            "match ∈ name / code / alias / partial〔名里含这串字且只有一个〕)· `unresolved`(input · missing ∈ "
            "unknown〔多个候选认不准〕/ not_collected〔席位表里没有〕· candidates ≤5 个候选名)—— 计数前剔除本行;"
            "解析成功的不足 2 个 ⇒ 只回说明行(不查共现)。只传 UUID 时返回与原来一样。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="get_cohort_history")
    def get_cohort_history(seat_ids: list[str], days: int = 90) -> list[dict[str, Any]]:
        if not seat_ids or len(seat_ids) < 2:
            raise DataSourceError(
                component="mcp/china-market",
                operation="get_cohort_history",
                root_cause=f"seat_ids 长度 {len(seat_ids) if seat_ids else 0} < 2 · 共现需至少 2 席位",
            )
        days = max(1, min(int(days), 365))
        cutoff = today_cn() - timedelta(days=days)
        ids, names = split_seat_inputs(list(seat_ids))
        meta: dict[str, Any] | None = None
        if names:
            with db_session() as conn:
                resolved, unresolved = resolve_seat_names(conn, names)
            # 🔴 回修 11(评审 G):去重后再判数 —— 两个不同的名字解析到同一个席位时只剩一个席位,
            #    原来按去重前的列表判 ⇒ 照查共现、查出空结果,读方读成「这两个席位没有共现」
            ids, same_seat = merge_seat_ids(ids, resolved)
            note = "本行不是数据:席位名解析结果(计数前剔除)"
            if same_seat:
                note += " · " + ";".join(
                    f"{' / '.join(g['inputs'])} 是同一个席位({g['seat_name'] or g['seat_id']})"
                    for g in same_seat
                )
            if len(ids) < 2:
                note += (
                    " · 去重后只剩一个席位 ⇒ 查不了共现(不是「没有共现」)"
                    if same_seat
                    else " · 解析成功的不足 2 个 ⇒ 没查共现"
                )
            meta = {
                "_row_kind": "seat_resolution",
                "resolved": resolved,
                "unresolved": unresolved,
                "same_seat": same_seat,
                "seat_ids_used": ids,
                "note": note,
            }
            if len(ids) < 2:
                return [meta]
        seat_ids = ids
        sql = """
            SELECT
                a.trade_date, a.stock_code,
                COUNT(DISTINCT a.seat_id) AS cohort_count,
                st.name AS stock_name
            FROM actions a
            LEFT JOIN stocks st ON a.stock_code = st.code
            WHERE a.seat_id = ANY(%s) AND a.trade_date >= %s
            GROUP BY a.trade_date, a.stock_code, st.name
            HAVING COUNT(DISTINCT a.seat_id) >= 2
            ORDER BY a.trade_date DESC, cohort_count DESC
        """
        with db_session() as conn, conn.execute(sql, (list(seat_ids), cutoff)) as cur:
            rows = cur.fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = cast(dict, r)
            out.append(
                {
                    "trade_date": _to_iso_date(d.get("trade_date")),
                    "stock_code": str(d.get("stock_code") or ""),
                    "stock_name": str(d.get("stock_name") or ""),
                    "cohort_count": int(d.get("cohort_count") or 0),
                }
            )
        return [meta, *out] if meta is not None else out

    @server.tool(
        name="query_actions_by_scenario",
        description=(
            "按场景筛选 Action 历史 · 配 hot-money-comprehensive / theme-comprehensive 用。 参数(全可选 · 空字符串 / "
            "None 不过滤): mcap_min_bn / mcap_max_bn(亿元市值范围 · 来自 stocks.market_cap_bn)· narrative(叙事关键词 "
            "· 模糊匹配 actions.theme + stocks.industry)· stage(action_stage_enum 取值)· "
            "trader_tier(trader_tier_enum)· days(回溯天数 · 默认 180 · 上限 365)。 返回 dict {actions: [...], "
            "sample_size: N, win_rate_t5: float|None}(win_rate_t5 = T+5 正回报比例 · 样本 <10 返回 None)。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="query_actions_by_scenario")
    def query_actions_by_scenario(
        mcap_min_bn: float | None = None,
        mcap_max_bn: float | None = None,
        narrative: str = "",
        stage: str = "",
        trader_tier: str = "",
        days: int = 180,
    ) -> dict[str, Any]:
        days = max(1, min(int(days), 365))
        cutoff = today_cn() - timedelta(days=days)
        clauses: list[str] = ["a.trade_date >= %s"]
        params: list[Any] = [cutoff]
        if mcap_min_bn is not None:
            clauses.append("st.market_cap_bn >= %s")
            params.append(float(mcap_min_bn))
        if mcap_max_bn is not None:
            clauses.append("st.market_cap_bn <= %s")
            params.append(float(mcap_max_bn))
        if narrative:
            clauses.append("(a.theme ILIKE %s OR st.industry ILIKE %s)")
            kw = f"%{narrative}%"
            params.extend([kw, kw])
        if stage:
            clauses.append("a.stage = %s")
            params.append(stage)
        if trader_tier:
            clauses.append("tr.tier = %s")
            params.append(trader_tier)
        where = " AND ".join(clauses)
        sql = f"""
            SELECT
                a.action_id, a.trade_date, a.seat_id, a.stock_code,
                a.net_amount, a.buy_amount, a.sell_amount, a.trader_id,
                a.attribution_type, a.stage, a.theme, a.cohort_seat_ids,
                a.t1_return, a.t5_return, a.t20_return,
                a.t1_status, a.t5_status, a.t20_status,
                st.name AS stock_name
            FROM actions a
            LEFT JOIN stocks st ON a.stock_code = st.code
            LEFT JOIN traders tr ON a.trader_id = tr.trader_id
            WHERE {where}
            ORDER BY a.trade_date DESC
            LIMIT 1000
        """  # noqa: S608  -- where 由白名单 clauses 构建 · params 走 psycopg 占位 · 无注入风险
        with db_session() as conn, conn.execute(sql, tuple(params)) as cur:
            rows = cur.fetchall()
        actions = [_row_to_action(cast(dict, r)) for r in rows]
        # T+5 胜率(样本 < 10 不计 · 反偷懒 · 不报小样本伪结论)
        valid_t5 = [
            a["t5_return"]
            for a in actions
            if a["t5_return"] is not None and a["t5_status"] == "normal"
        ]
        win_rate_t5 = None
        if len(valid_t5) >= 10:
            wins = sum(1 for r in valid_t5 if cast(float, r) > 0)
            win_rate_t5 = round(wins / len(valid_t5), 4)
        return {
            "actions": actions,
            "sample_size": len(actions),
            "win_rate_t5": win_rate_t5,
            "filter": {
                "mcap_min_bn": mcap_min_bn,
                "mcap_max_bn": mcap_max_bn,
                "narrative": narrative or None,
                "stage": stage or None,
                "trader_tier": trader_tier or None,
                "days": days,
            },
        }

    @server.tool(
        name="get_top_tier_list",
        description=(
            "当前 active 状态超一线游资列表(tier=top1 · status=active)。"
            " 返回 list[dict] · 字段同 get_trader_profile · 按 updated_at 降序。"
            " 🟢 DEC-154:limit 默认 30(clamp≤100)· include_profile=False(默认)精瘦砍 12 维 profile JSONB,"
            "只返 trader_id/name/tier/status/primary_seat_name 等标量;需完整画像传 include_profile=True 或"
            " get_trader_profile(trader_id) 单取。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="get_top_tier_list")
    def get_top_tier_list(limit: int = 30, include_profile: bool = False) -> list[dict[str, Any]]:
        sql = """
            SELECT
                t.trader_id, t.name, t.tier, t.status, t.profile,
                t.primary_seat_id, t.created_at, t.updated_at,
                s.seat_name AS primary_seat_name,
                s.seat_code AS primary_seat_code
            FROM traders t
            LEFT JOIN seats s ON t.primary_seat_id = s.seat_id
            WHERE t.tier = 'top1' AND t.status = 'active'
            ORDER BY t.updated_at DESC
            LIMIT %(limit)s
        """
        with (
            db_session() as conn,
            conn.execute(sql, {"limit": max(1, min(int(limit), 100))}) as cur,
        ):
            rows = cur.fetchall()
        out = [_row_to_trader(cast(dict, r)) for r in rows]
        if not include_profile:
            # DEC-154:默认砍 12 维 profile JSONB(detail 走 get_trader_profile)
            for r in out:
                r.pop("profile", None)
        return out

    @server.tool(
        name="classify_stage",
        description=(
            "按当日 daily_quotes 历史识别股票连板阶段。"
            " 算法 · 从 trade_date 倒推 · 当日涨幅达该票**所在板**的涨停线视为涨停"
            "(主板 / 创业板科创板 / 北交所 三档 · 判据单一真相 = `core.board_rules`;"
            "北交所是 ±30% 不是 ±20% —— 旧版按 ±20% 判,会把一次 25% 的上涨算成涨停)。"
            " 返回 first_board(1 板)/ second_board(2 板)/ high_bar(≥3 板)/ busted(炸板:今日跌)/ other。"
            " trade_date ISO 'YYYY-MM-DD'。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="classify_stage")
    def classify_stage(code: Code, trade_date: str) -> str:
        try:
            d = date.fromisoformat(trade_date)
        except ValueError as e:
            raise DataSourceError(
                component="mcp/china-market",
                operation="classify_stage",
                root_cause=f"trade_date='{trade_date}' 不是合法 ISO 日期: {e}",
            ) from e
        raw_code, _ = extract_raw_code(code)
        # PLAN 1.14 · 涨停阈值走 `core.board_rules` 单一真相:
        # 原实现把北交所也按 19.85 判(真值 ±30%),且 `("8","43")` 漏 920 号段。
        from src.core.board_rules import MAIN_BOARD_DETECT_PCT, limit_detect_pct

        threshold = limit_detect_pct(raw_code) or MAIN_BOARD_DETECT_PCT
        # 取截至 trade_date 最近 10 个交易日(应足够覆盖 high_bar 场景)
        sql = """
            SELECT trade_date, close,
                   LAG(close) OVER (ORDER BY trade_date) AS prev_close
            FROM daily_quotes
            WHERE code = %s AND trade_date <= %s
            ORDER BY trade_date DESC
            LIMIT 10
        """
        with db_session() as conn, conn.execute(sql, (raw_code, d)) as cur:
            rows = cur.fetchall()
        if not rows:
            return "other"
        # rows 已按 trade_date 降序 · 第 0 行就是查询日
        recs = [cast(dict, r) for r in rows]
        # LAG 在降序 ORDER 下意义反 · 重新算 prev_close
        # 转升序后再用 i-1 算
        recs_asc = sorted(recs, key=lambda r: r["trade_date"])
        # 找查询日索引
        target_idx = None
        for i, r in enumerate(recs_asc):
            if _to_iso_date(r["trade_date"]) == d.isoformat():
                target_idx = i
                break
        if target_idx is None:
            return "other"
        # 当日是否涨停
        target = recs_asc[target_idx]
        if target_idx == 0:
            return "other"  # 第一行无前收 · 无法判
        prev_close = _to_float(recs_asc[target_idx - 1].get("close"))
        target_close = _to_float(target.get("close"))
        if prev_close is None or target_close is None or prev_close <= 0:
            return "other"
        target_pct = (target_close - prev_close) / prev_close * 100
        # busted = 当日跌(炸板:之前涨停过但今日跌停或大跌)
        if target_pct < -3.0:
            # 检查前一日是否涨停
            if target_idx >= 2:
                prev_prev = _to_float(recs_asc[target_idx - 2].get("close"))
                if prev_prev and prev_close > 0:
                    prev_pct = (prev_close - prev_prev) / prev_prev * 100
                    if prev_pct >= threshold:
                        return "busted"
            return "other"
        # 当日不涨停 → other
        if target_pct < threshold:
            return "other"
        # 当日涨停 → 倒推连板天数
        consecutive = 1
        for i in range(target_idx - 1, 0, -1):
            cur_close = _to_float(recs_asc[i].get("close"))
            prev = _to_float(recs_asc[i - 1].get("close"))
            if cur_close is None or prev is None or prev <= 0:
                break
            pct = (cur_close - prev) / prev * 100
            if pct >= threshold:
                consecutive += 1
            else:
                break
        if consecutive == 1:
            return "first_board"
        if consecutive == 2:
            return "second_board"
        return "high_bar"

    logger.info(f"trader tools registered on server={server.name} · 6 工具(阶段 2-2)")


__all__ = ["register_trader_tools"]
