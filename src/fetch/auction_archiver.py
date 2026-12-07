"""竞价快照存档(09:26 · 纯落库不推卡 · 0 LLM · 红线 7/8 安全)

⚠️ DEC-171 钦定(2026-08-01)· 施工权威 = docs/redesign-2026-08/modules/design_C_trigger.md §2.1
   批1 提前开跑攒真量比基线(不落库就永远无法回放调参)· 批2 扳机/回放为读方。

## 设计

- **覆盖集** = holdings(全账户 closed_at IS NULL)∪ trigger_ledger status='armed'
  (全部 · 不只 executable · ≤150 截断 · executable 优先 + armed_at 新者优先 · 超限必 log)
  ∪ 4 旗舰 ETF(510300/510050/510500/159919)。
- **取数**:iFinD 实时行情批量(复用 `market_fuse._fetch_quote_rows` · DEC-230 · 原腾讯 GBK 报文)· 09:26 时点
  现价 = 竞价撮合价(09:25 集合竞价已定 · 连续竞价 09:30 才开始):
  price = 竞价撮合价 · last_close = 昨收 · volume_hand = 成交量(手 → ×N 股)· amount_wan = 成交额(万 → ×1eN 元)。
- **派生**:gap_pct = (auction_price/prev_close − 1)×100;
  amt_ratio = 竞价成交额 ÷ daily_quotes 昨日全天成交额(冷启动量比口径 · 码缺昨日行 → NULL)。
- **落库**:auction_snapshot_daily ON CONFLICT (trade_date, code) 幂等刷新 · source='ifind_realtime'
  (2026-09-17 切换前的行是腾讯报文 · 标 'tencent' 如实保留)·
  cancel_rate 批1 恒 NULL(iFinD 撤单率增强 = 批2 · DO UPDATE 不覆盖该列防回填被清)。
- 停牌/无行情码(price≤0 或无返回)跳过不写(无竞价事实 · 不伪造)· 计数入 log。
"""

from __future__ import annotations

from datetime import date as date_type
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.fetch.market_fuse import _ETF_PREFIXED, ETF_CODES, _fetch_quote_rows

logger = get_logger("fetch")

_ARMED_CODES_CAP = 150  # armed 触发器码截断上限(超限按 executable 优先+armed_at 新者 · 必 log)


# ════════════════════ 纯函数(单测覆盖) ════════════════════


def compute_gap_pct(auction_price: float | None, prev_close: float | None) -> float | None:
    """竞价高开 % = (auction_price/prev_close − 1)×100 · None/非正锚 → None(不伪造)"""
    if auction_price is None or auction_price <= 0 or prev_close is None or prev_close <= 0:
        return None
    return round((auction_price / prev_close - 1) * 100, 4)


def compute_amt_ratio(auction_amount: float | None, prev_amount: float | None) -> float | None:
    """竞价额/昨日全天成交额(冷启动量比口径)· 昨日行缺/非正 → None"""
    if auction_amount is None or auction_amount < 0 or prev_amount is None or prev_amount <= 0:
        return None
    return round(auction_amount / prev_amount, 6)


def _to_quote_code(code: str) -> str:
    """存档码 → 行情请求码(`sh510300` 前缀形态 · `ifind_realtime` 按前缀转 iFinD 代码):
    4 旗舰 ETF 走显式 prefix 表;其余基金码按号段推;个股裸码直传

    (裸 5/1 开头非 A 股个股号段 · _normalize_code_with_prefix 推不出 → 此处兜住持仓含 ETF 的场景)
    """
    if code in _ETF_PREFIXED:
        return _ETF_PREFIXED[code]
    if code.startswith("5"):
        return f"sh{code}"  # 沪基金(51/56/58 ETF 等)
    if code.startswith(("15", "16", "18")):
        return f"sz{code}"  # 深基金
    return code


# ════════════════════ 覆盖集 + 昨日额(PG) ════════════════════


def _collect_target_codes() -> tuple[list[str], dict[str, int]]:
    """覆盖集 = 持仓 ∪ armed 触发器码(≤150 截断)∪ 4 旗舰 ETF **∪ 证据包宇宙** · 返 (codes, 构成统计)

    🔴 **2026-09-08 B5-7 补第四源(证据包宇宙)· 这是一条接缝病,不是接线病**:

    本模块的覆盖集是 DEC-171 批1 为「攒真量比基线」定的 —— 持仓 + armed 腿 + 4 只 ETF
    ≈ **20 只**。而证据包后来开始按 `select_persona_universe`(**~200 只**)问它竞价段
    ⇒ 96% 的行取不到,**而两个部件各自都没有写错**(铁律 47 D2:读不到会报错,
    读到旧的/缺的不会 —— 这里连报错都没有,只是渲染成 null)。

    ⇒ **不维护第二份名单**(那是铁律 40.2 的镜像对病,两份迟早分叉)——
    直接复用消费方自己的宇宙函数 `chip_persona.select_persona_universe`,
    **接缝由构造保证**:证据包宇宙变了,采集面自动跟着变。

    ⚠️ 取数成本:iFinD 实时行情批量取(行情池 · 不占基础池),一次在 09:26。
    ⚠️ **取不到宇宙不算致命**:降级回原三源并 log(竞价段少几只 ≫ 整个 job 挂掉)。
    """
    with (
        db_session() as conn,
        conn.execute("SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL") as cur,
    ):
        holding_codes = {str(r["code"]) for r in cur.fetchall()}
    sql_armed = """
        SELECT code FROM (
            SELECT DISTINCT ON (code) code,
                   (tier = 'executable') AS is_exec, armed_at
            FROM trigger_ledger
            WHERE status = 'armed'
            ORDER BY code, (tier = 'executable') DESC, armed_at DESC
        ) t
        ORDER BY is_exec DESC, armed_at DESC
    """
    with db_session() as conn, conn.execute(sql_armed) as cur:
        armed_all = [str(r["code"]) for r in cur.fetchall()]
    if len(armed_all) > _ARMED_CODES_CAP:
        logger.warning(
            f"auction_archiver · armed 码 {len(armed_all)} 超上限 {_ARMED_CODES_CAP} · "
            f"截断 {len(armed_all) - _ARMED_CODES_CAP}(executable 优先+armed_at 新者 · "
            f"no silent caps)"
        )
    armed_codes = armed_all[:_ARMED_CODES_CAP]
    # B5-7 · 第四源:证据包宇宙(消费方自己的函数 · 不另维护一份名单)
    pack_codes: set[str] = set()
    try:
        from src.fetch.chip_persona import select_persona_universe

        with db_session() as conn:
            pack_codes = {str(u["code"]) for u in select_persona_universe(conn) if u.get("code")}
    except Exception as e:  # noqa: BLE001 · 降级回三源,别让整个 job 挂掉
        logger.warning(
            f"auction_archiver · 证据包宇宙取不到 · 降级回「持仓∪armed∪ETF」"
            f"(竞价段会少几只)· {type(e).__name__}: {e!s:.120}"
        )
    codes = sorted(holding_codes | set(armed_codes) | set(ETF_CODES) | pack_codes)
    stats = {
        "holdings_n": len(holding_codes),
        "armed_n": len(armed_codes),
        "armed_truncated": max(0, len(armed_all) - _ARMED_CODES_CAP),
        "etf_n": len(ETF_CODES),
        # 🔴 如实印「证据包宇宙贡献了几只」—— 它为 0 时要么是真没有,要么是上面降级了,
        #    两者在行数上一样(铁律 43.3)⇒ 降级路径必 log,这个数只作构成读数
        "pack_universe_n": len(pack_codes),
        "pack_only_n": len(pack_codes - holding_codes - set(armed_codes) - set(ETF_CODES)),
    }
    return codes, stats


def _prev_amounts(codes: list[str], today: date_type) -> dict[str, float]:
    """per-code 昨日(< today 最近交易日)daily_quotes 全天成交额(元)· 缺行 → 不含该码"""
    if not codes:
        return {}
    sql = """
        SELECT DISTINCT ON (code) code, amount::float8 AS amount
        FROM daily_quotes
        WHERE code = ANY(%(codes)s) AND trade_date < %(today)s AND amount > 0
        ORDER BY code, trade_date DESC
    """
    with db_session() as conn, conn.execute(sql, {"codes": codes, "today": today}) as cur:
        return {str(r["code"]): float(r["amount"]) for r in cur.fetchall()}


# ════════════════════ 落库 + 编排 ════════════════════

_UPSERT_SQL = """
    INSERT INTO auction_snapshot_daily
        (trade_date, code, auction_price, auction_volume, auction_amount,
         prev_close, gap_pct, amt_ratio, source)
    VALUES (%(trade_date)s, %(code)s, %(auction_price)s, %(auction_volume)s,
            %(auction_amount)s, %(prev_close)s, %(gap_pct)s, %(amt_ratio)s, 'ifind_realtime')
    ON CONFLICT (trade_date, code) DO UPDATE SET
        auction_price = EXCLUDED.auction_price,
        auction_volume = EXCLUDED.auction_volume,
        auction_amount = EXCLUDED.auction_amount,
        prev_close = EXCLUDED.prev_close,
        gap_pct = EXCLUDED.gap_pct,
        amt_ratio = EXCLUDED.amt_ratio,
        source = EXCLUDED.source
"""
# 注:cancel_rate 不在 INSERT/UPDATE 列(批1 恒 NULL · 批2 iFinD 回填后同日重跑不清洗)


def run_auction_archive() -> dict[str, Any]:
    """09:26 竞价快照存档主流程:覆盖集 → iFinD 实时行情批量 → gap/amt_ratio → bulk upsert · 返统计"""
    today = today_cn()
    codes, stats = _collect_target_codes()
    quotes = _fetch_quote_rows([_to_quote_code(c) for c in codes])
    prev_amt = _prev_amounts(codes, today)

    rows: list[dict[str, Any]] = []
    missing_prev_close_n = 0
    no_quote_n = 0
    for code in codes:
        q = quotes.get(code)
        price = q.get("price") if q else None
        if price is None or price <= 0:
            no_quote_n += 1  # 停牌/源缺 · 无竞价事实不伪造
            continue
        prev_close = q.get("last_close") if q else None
        if prev_close is None or prev_close <= 0:
            missing_prev_close_n += 1
            prev_close = None
        vol_hand = q.get("volume_hand") if q else None
        amount_wan = q.get("amount_wan") if q else None
        auction_amount = round(amount_wan * 1e4, 2) if amount_wan is not None else None
        rows.append(
            {
                "trade_date": today,
                "code": code,
                "auction_price": price,
                "auction_volume": int(vol_hand * 100) if vol_hand is not None else None,
                "auction_amount": auction_amount,
                "prev_close": prev_close,
                "gap_pct": compute_gap_pct(price, prev_close),
                "amt_ratio": compute_amt_ratio(auction_amount, prev_amt.get(code)),
            }
        )

    written = 0
    if rows:
        with db_session() as conn:
            conn.cursor().executemany(_UPSERT_SQL, rows)
        written = len(rows)

    logger.info(
        f"auction_archiver · date={today} codes={len(codes)}"
        f"(持仓 {stats['holdings_n']} / armed {stats['armed_n']}"
        f"[截断 {stats['armed_truncated']}] / ETF {stats['etf_n']})"
        f" written={written} no_quote={no_quote_n} missing_prev_close={missing_prev_close_n}"
    )
    return {
        "codes_n": len(codes),
        "written": written,
        "missing_prev_close_n": missing_prev_close_n,
        # DEC-171 批2 ③:两阶段合并 · Phase 2 扳机 eval 复用同一次行情拉取(quotes)与
        # 昨日额(prev_amt),不重复请求(design_C §2.1 时序预算 20s 的前提)
        "quotes": quotes,
        "prev_amt": prev_amt,
    }



__all__ = [
    "compute_amt_ratio",
    "compute_gap_pct",
    "run_auction_archive",
]
