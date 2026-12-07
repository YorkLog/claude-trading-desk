"""DEC-070 P0 回填脚本 · 只剩三张等周一换源的表(南向 / 质押 / 高管增减持)

原 9 表综合回填(2026-05-18)。🔴 DEC-230(2026-09-17)删掉其中 6 个已被 iFinD 单写方取代的 akshare 分支:
个股资金流(`ifind_capflow`)· 大宗明细与汇总(`ifind_block_trade`)· AH 溢价(`ifind_ah_premium`)·
实控人 / 公司资料(`ifind_supplement` slot3)。
剩下三张(`southbound_flow_daily` / `share_pledge_history` / `insider_trades_history`)的 iFinD 数据池报表
走基础池,本周基础池已耗尽 ⇒ 周一(2026-09-21)真调对比后换源,届时本脚本整份删除。
`intel_jobs` 06:30 晨间回补仍按表过期调用 southbound / insider_trades 两个子项。

用法:
    python scripts/backfill_dec070_p0.py --sub southbound
    python scripts/backfill_dec070_p0.py --sub insider_trades
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from typing import Any

import akshare as ak

sys.path.insert(0, "C:/trading-desk")
from src.core.logging import get_logger
from src.core.southbound_units import southbound_cum_to_yi
from src.db.pool import db_session

logger = get_logger("fetch")  # DEC-070 backfill 用 fetch 频道

# ============================================================
# Helpers
# ============================================================


def _safe_float(v: Any) -> float | None:
    if v is None or str(v) == "nan":
        return None
    try:
        s = str(v).replace("%", "").replace(",", "").strip()
        if not s:
            return None
        return float(s)
    except (TypeError, ValueError):
        return None


def _safe_int(v: Any) -> int | None:
    f = _safe_float(v)
    if f is None:
        return None
    try:
        return int(f)
    except (TypeError, ValueError):
        return None


def _safe_date(v: Any) -> date | None:
    if v is None or str(v) == "nan":
        return None
    if isinstance(v, date):
        return v
    if hasattr(v, "date") and callable(v.date):
        return v.date()
    try:
        return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


# ============================================================
# 4 · southbound_flow_daily(2631 行历史 · 一次到位)
# ============================================================


def backfill_southbound_flow() -> int:
    """ak.stock_hsgt_hist_em(symbol='南向资金') · 只写净额 / 累计两列.

    🪦 买入 / 卖出成交额与恒指两列(`buy_amount_yi` / `sell_amount_yi` / `hsi_close` / `hsi_change_pct`)
    2026-11-23 起停写(DEC-339 · 用户(略)):前两列没有读方,恒指另有 `benchmark_quotes` 的 HSI 全量序列;
    列留在表里、历史值不动。
    """
    logger.info("backfill_southbound_flow start")
    try:
        df = ak.stock_hsgt_hist_em(symbol="南向资金")
    except Exception as e:
        logger.error(f"stock_hsgt_hist_em south fail: {type(e).__name__}: {e!s:.150}")
        return 0
    if df is None or df.empty:
        return 0
    upserted = 0
    with db_session() as conn:
        cur = conn.cursor()
        for _, r in df.iterrows():
            d = _safe_date(r.get("日期"))
            if not d:
                continue
            row = {
                "snapshot_date": d,
                "daily_net_buy_yi": _safe_float(r.get("当日成交净买额")),
                # ⚠️ A22-P0-1 治本(2026-07-23 FIX-1):vendor「历史累计净买额」=万亿港元 →
                # 走 src/core/southbound_units 共享 ×1e4 归一(与主 job 同调 · 单一真相)。
                # 本路径 07-19 漏改 → em 南向 T+1 使每晨 06:30 auto-backfill 全量 upsert
                # 把回填成果整表翻盘回 vendor 原值(修复失效根因 · 恒等式违例 2564 行)。
                "cumulative_net_buy_yi": southbound_cum_to_yi(r.get("历史累计净买额")),
            }
            cur.execute(
                """
                INSERT INTO southbound_flow_daily
                (snapshot_date, daily_net_buy_yi, cumulative_net_buy_yi)
                VALUES (%(snapshot_date)s, %(daily_net_buy_yi)s, %(cumulative_net_buy_yi)s)
                ON CONFLICT (snapshot_date) DO UPDATE SET
                    -- 🪦 DEC-339(2026-11-23):买卖额与恒指四列停写 · 列与历史值不动
                    daily_net_buy_yi = EXCLUDED.daily_net_buy_yi,
                    cumulative_net_buy_yi = EXCLUDED.cumulative_net_buy_yi
                """,
                row,
            )
            upserted += 1
    logger.info(f"southbound_flow_daily done · upserted={upserted}")
    return upserted


# ============================================================
# 5 · share_pledge_history(125309 行当前 snapshot · 一次到位)
# ============================================================


def backfill_share_pledge() -> int:
    """ak.stock_gpzy_pledge_ratio_detail_em · 125309 行"""
    logger.info("backfill_share_pledge start")
    try:
        df = ak.stock_gpzy_pledge_ratio_detail_em()
    except Exception as e:
        logger.error(f"stock_gpzy_pledge_ratio_detail_em fail: {type(e).__name__}: {e!s:.150}")
        return 0
    if df is None or df.empty:
        return 0
    today = datetime.now().date()
    upserted = 0
    seq_counter: dict[tuple, int] = {}
    with db_session() as conn:
        cur = conn.cursor()
        for _, r in df.iterrows():
            code = str(r.get("股票代码") or "").zfill(6)
            holder = str(r.get("股东名称") or "")
            if not code or not holder:
                continue
            key = (today, code, holder)
            seq_counter[key] = seq_counter.get(key, 0) + 1
            seq = seq_counter[key]
            row = {
                "snapshot_date": today,
                "code": code,
                "name": str(r.get("股票简称") or ""),
                "holder_name": holder,
                "pledge_shares": _safe_int(r.get("质押股份数量")),
                "pledge_pct_of_holder": _safe_float(r.get("占所持股份比例")),
                "pledge_pct_of_total": _safe_float(r.get("占总股本比例")),
                "pledgee_institution": str(r.get("质押机构") or ""),
                "seq": seq,
            }
            cur.execute(
                """
                INSERT INTO share_pledge_history
                (snapshot_date, code, name, holder_name, pledge_shares,
                 pledge_pct_of_holder, pledge_pct_of_total, pledgee_institution, seq)
                VALUES (%(snapshot_date)s, %(code)s, %(name)s, %(holder_name)s,
                        %(pledge_shares)s, %(pledge_pct_of_holder)s,
                        %(pledge_pct_of_total)s, %(pledgee_institution)s, %(seq)s)
                ON CONFLICT (snapshot_date, code, holder_name, seq) DO UPDATE SET
                    pledge_shares = EXCLUDED.pledge_shares,
                    pledge_pct_of_holder = EXCLUDED.pledge_pct_of_holder,
                    pledge_pct_of_total = EXCLUDED.pledge_pct_of_total,
                    pledgee_institution = EXCLUDED.pledgee_institution
                """,
                row,
            )
            upserted += 1
            if upserted % 5000 == 0:
                logger.info(f"share_pledge upserted {upserted}")
    logger.info(f"share_pledge_history done · upserted={upserted}")
    return upserted


# ============================================================
# 6 · insider_trades_history(144172 行累积 · 一次到位)
# ============================================================


def upsert_insider_trades_df(df: Any) -> int:
    """把 `stock_ggcg_em` 的 DataFrame 落库 —— **全仓唯一一份列名映射**(`pending_work #413`)。

    🔴 **为什么把它从 `backfill_insider_trades` 里拆出来(2026-09-08)**:
    17:40 生产 job 与本回补脚本此前**各写一份映射**,而生产那份四组列名全错、每天静默返 0
    (真源没有 `变动日期` / `公告日期`,`持股变动信息-增减` 是方向字符串不是数量)。
    修法是让 job 复用本函数 —— 但**不能连取数一起复用**:DEC-162 P2-2 要求 job 区分
    「源真挂 ⇒ 返 `error` 键触发 C7 软失败告警」与「源可达但空 ⇒ `status='empty'` 不误报」,
    而本脚本(CLI 用)对两者都返 0。⇒ **取数留在各自那侧,映射只此一份。**

    🪦 **这一路只补行,不碰 职务 / 变动金额 / 成交均价 三列(DEC-339 · 2026-11-23 用户(略))**:
    东财 `stock_ggcg_em` 的真实 16 列里本来就没有这三个字段(2026-09-08 真调),它写的行三列恒空;
    三列只由 tushare 头源 `intel_jobs._insider_from_tushare` 写。⇒ 新插的行这三列留 NULL,冲突时不改它们。
    """
    upserted = 0
    seq_counter: dict[tuple, int] = {}
    with db_session() as conn:
        cur = conn.cursor()
        for _, r in df.iterrows():
            announce_d = _safe_date(r.get("公告日") or r.get("变动截止日") or r.get("变动开始日"))
            code = str(r.get("代码") or "").zfill(6)
            holder = str(r.get("股东名称") or "")
            if not announce_d or not code or not holder:
                continue
            key = (announce_d, code, holder)
            seq_counter[key] = seq_counter.get(key, 0) + 1
            seq = seq_counter[key]
            row = {
                "announce_date": announce_d,
                "code": code,
                "name": str(r.get("名称") or ""),
                "holder_name": holder,
                # 真实字段(2026-05-18 真测):'持股变动信息-增减' = '增持'/'减持' 字符串
                # '持股变动信息-变动数量' = 变动股数(万股)· '变动开始日' / '变动截止日' / '公告日'
                "change_type": str(r.get("持股变动信息-增减") or ""),
                "change_shares": _safe_int(r.get("持股变动信息-变动数量")),
                "hold_after_shares": _safe_int(r.get("变动后持股情况-持股总数")),
                "seq": seq,
            }
            cur.execute(
                """
                INSERT INTO insider_trades_history
                (announce_date, code, name, holder_name,
                 change_type, change_shares, hold_after_shares, seq)
                VALUES (%(announce_date)s, %(code)s, %(name)s, %(holder_name)s,
                        %(change_type)s, %(change_shares)s,
                        %(hold_after_shares)s, %(seq)s)
                ON CONFLICT (announce_date, code, holder_name, seq) DO UPDATE SET
                    -- 🔴 空不覆盖有(旧台账 #1184 · 2026-11-23):这一路紧跟 tushare 写方之后跑、每天重写整段历史 ⇒
                    --    原写法直接取 EXCLUDED,把 tushare 已写的值抹掉(生产库只读核:近 60 日 740 行丢了股东类型 · 255 行丢了均价)。
                    -- 🪦 DEC-339(2026-11-23):职务 / 变动金额 / 成交均价 三列这一路整列不写(插入留 NULL · 冲突不改),只归 tushare 头源。
                    name = COALESCE(NULLIF(EXCLUDED.name, ''), insider_trades_history.name),
                    change_type = COALESCE(
                        NULLIF(EXCLUDED.change_type, ''), insider_trades_history.change_type
                    ),
                    change_shares = COALESCE(EXCLUDED.change_shares, insider_trades_history.change_shares),
                    hold_after_shares = COALESCE(
                        EXCLUDED.hold_after_shares, insider_trades_history.hold_after_shares
                    )
                """,
                row,
            )
            upserted += 1
            if upserted % 5000 == 0:
                logger.info(f"insider_trades upserted {upserted}")
    logger.info(f"insider_trades_history done · upserted={upserted}")
    return upserted


def backfill_insider_trades() -> int:
    """CLI / `morning_backfill` 入口:取数 + 落库(映射走 `upsert_insider_trades_df`)。"""
    logger.info("backfill_insider_trades start")
    try:
        df = ak.stock_ggcg_em(symbol="全部")
    except Exception as e:
        logger.error(f"stock_ggcg_em fail: {type(e).__name__}: {e!s:.150}")
        return 0
    if df is None or df.empty:
        return 0
    return upsert_insider_trades_df(df)


# ============================================================


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--sub", default="all", choices=["all", "southbound", "share_pledge", "insider_trades"]
    )
    args = p.parse_args()

    if args.sub in ("all", "southbound"):
        backfill_southbound_flow()
    if args.sub in ("all", "share_pledge"):
        backfill_share_pledge()
    if args.sub in ("all", "insider_trades"):
        backfill_insider_trades()


if __name__ == "__main__":
    main()
