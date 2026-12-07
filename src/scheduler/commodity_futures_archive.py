"""DEC-058 商品期货扩展 · 持仓榜 archive 函数(2026-05-07)

⚠️ DEC-058 钦定(2026-05-07)· 重大变更需用户当场拍板
   详见 docs/decisions/DEC-058-commodity-futures-extension.md

🪦 2026-11-16:原 4 个 archive 函数里的三个 —— `archive_futures_quotes`(分钟级行情)· `archive_futures_news`(新闻舆情)·
`archive_swine_spot`(生猪现货价)—— 的写方作业已随商品封存链停用、满回滚期删除(DEC-337),三个函数没有任何调用方,
用户 2026-11-16 确认后连同只给它们用的 `_FUTURES_MAIN_SYMBOLS` / `_SWINE_KEYWORDS` / `_news_hash` 一并删除;
三张表 `futures_quotes_archive` / `futures_news_archive` / `swine_spot_archive` 与历史行留着(读口照旧)。
🪦 2026-11-24:随新闻归档写方一起成了尾巴的新闻 → 品种代码标注函数与 54 品种词表(零调用方 · 只剩单测钉着)按设计稿 §16.3
死件清单删除(DEC-338);`futures_news_archive.matched_codes` 历史行照旧可读。

现役:
- archive_futures_position_rank() · 四大所持仓榜 → futures_position_rank_archive(回补脚本
  `scripts/backfill_cffex_position_rank.py` 用 `on_date` / `only` 参数)

设计:
- 所有函数 swallow 异常 · 不阻塞 scheduler
- INSERT ON CONFLICT DO NOTHING · 真 dedup
"""

from __future__ import annotations

from typing import Any

from src.core.logging import get_logger

# 2026-06-28 搬家海外(UTC+10)· 裸date/now→北京口径 防OS时区/DST偏移(DEC-047)
from src.core.time_utils import today_cn

logger = get_logger("db")


# ⚠️ DEC-122 批5-5 + 复审 B45-F2/F3(2026-06-10)· 持仓榜数值清洗(模块级纯函数 ·
# 复审 F3:原闭包不可行为测试 → 提升模块级 + table-driven 单测守护)
_BIGINT_MAX = 9_223_372_036_854_775_807


def _clean_oi(v: Any) -> int | None:
    """持仓量清洗:千分位逗号/空格剥离 → int · 不可解析/溢出 → None(调用方跳行)

    边界钦定(复审 B45-F2):
    - None / 空串 / 'nan' / '-' / '--' / float NaN → 0(缺失值 ≠ 坏行 · 同义输入同结局)
    - inf / 溢出 bigint → None 跳行(OverflowError 显式捕获 · 防逃逸毒化整所)
    """
    if v is None:
        return 0
    if isinstance(v, float) and v != v:  # float NaN(df.to_dict 常见)· 与字符串 'nan' 同义
        return 0
    try:
        if isinstance(v, str):
            v = v.replace(",", "").replace(" ", "").strip()
            if not v or v.lower() in ("nan", "-", "--"):
                return 0
        iv = int(round(float(v)))
    except (TypeError, ValueError, OverflowError):  # OverflowError: float('inf') → int
        return None
    if abs(iv) > _BIGINT_MAX:
        return None  # 垃圾/合计行溢出 · 跳行(诚实丢弃非 clamp)
    return iv


def _ak_call_with_zip_retry(fn: str, **kw: Any) -> Any:
    """DCE 持仓榜 zip 下载偶发损坏(BadZipFile)→ 短间隔 retry 3 次后降级"""
    import time as _time

    from src.mcp_servers._helpers import ak_call

    last: Exception | None = None
    for attempt in range(3):
        try:
            return ak_call(fn, **kw)
        except Exception as e:  # noqa: BLE001
            last = e
            if "BadZipFile" in str(e) or "zip" in str(e).lower():
                logger.warning(f"{fn} · zip 损坏 attempt {attempt + 1}/3 · 5s 后 retry")
                _time.sleep(5)
                continue
            raise
    raise last if last else RuntimeError(f"{fn} retry 用尽")


# ============= archive_futures_position_rank =============


#: 取数接口**真的接受日期参数**的所 —— 其余两所的 akshare 口无 date 参数,永远返当天。
_DATE_AWARE_EXCHANGES = frozenset({"DCE", "CFFEX"})


def archive_futures_position_rank(on_date: Any = None, only: set[str] | None = None) -> int:
    """四大所持仓榜存档(scheduler routine 工作日 21:00 后 · B4-5 起含中金所)

    `on_date`(date · 默认今天)= 回补用。**加参数而不是另写一个回补脚本**:
    另写脚本 = 第二份「多头行 rank / 空头行 rank+100 / 合计行跳过」的口径,
    而两份口径迟早会分叉(本轮 `#474` 治的正是同一件事)。

    🔴 **`on_date` 有一条硬约束,不遵守会静默写脏数据**:
    `get_rank_table_czce()` / `get_shfe_rank_table()` **不接受日期参数** ——
    它们**永远返当天**。拿 `on_date=2026-08-01` 调它们,
    写进库的会是「**今天的持仓榜挂着 08-01 这个日期**」,而且**不报任何错**
    (行数正常、字段齐全、看起来完全正确)。
    ⇒ 传 `on_date` 时 `only` 必须是 `_DATE_AWARE_EXCHANGES` 的子集,否则直接 raise。

    `only` = 只跑这几个所(回补用)。

    ⚠️ 2026-05-18 治本(用户钦定)· 真核 真核 真核 修 2 处:
    1. DCE 接口名 `get_dce_rank_table` → `futures_dce_position_rank`(旧名 deprecated · ak 真核 自报)
    2. DCE 真核 新接口必须传 date= 参数(YYYYMMDD)· 旧无参数版废弃
    联动 wrapper cron 真核 真核 18:30 → 21:00(三大所发布晚于 18:30 · 21:00 真核 真核 真核 真核 真核 全入库稳)

    数据源:ak.futures_dce_position_rank(date=) + get_rank_table_czce + get_shfe_rank_table
    写入:PG futures_position_rank_archive
    历史 bug:DEC-058 ship 起 0 行 · DCE 旧接口返 "该接口不可用" 提示但不抛异常 · 全 fail 静默

    Returns:
        写入条数
    """
    inserted = 0
    fail_exchanges: list[str] = []
    if on_date is not None:
        bad = set(only or set()) - _DATE_AWARE_EXCHANGES
        if only is None or bad:
            raise ValueError(
                f"on_date={on_date} 只能配 only ⊆ {sorted(_DATE_AWARE_EXCHANGES)} —— "
                f"CZCE/SHFE 的 akshare 口无日期参数、永远返当天,"
                f"拿它回补会把今天的榜写成历史日且不报错(收到 only={only})"
            )
    try:
        from src.db.pool import db_session
        from src.mcp_servers._helpers import df_to_records

        # 2026-06-28 搬家海外(UTC+10)· 裸date/now→北京口径 防OS时区/DST偏移(DEC-047)
        today = on_date or today_cn()
        today_str = today.strftime("%Y%m%d")


        # DEC-058 P0-1 修(2026-05-07): CZCE 真名 get_rank_table_czce(不是 get_czce_rank_table)
        # 2026-05-18 治本: DCE 真核 改 futures_dce_position_rank(需 date=YYYYMMDD)
        # CZCE 返 dict[symbol -> DataFrame] · DCE/SHFE 返 DataFrame
        # L-D-43 真核字段重构 · 当前简化:每 rank 真展开成 long + short 两行(rank=N 多头 / rank=N+100 空头)
        # 🔴 **B4-5(2026-09-08)· CFFEX 补进来** —— 此前三个**商品**所都在存,
        #    而**中金所一行都没有** ⇒ 股指期货(IF/IC/IH/IM)与国债期货(T/TF/TS/TL)的
        #    **席位层多空零覆盖**。这条缺口的代价是结构性的:期货是零和的,
        #    `openInterest` 只有一个数,**不存在「空单增加而多单没增加」**
        #    ⇒ 「谁在加空」只能靠会员持仓排名回答,没有它就只能靠基差猜。
        #
        #    真调(2026-09-08):`get_cffex_rank_table(date=)` 返 dict[合约 → DataFrame],
        #    **列名与三个商品所逐字相同**(`long_party_name` / `long_open_interest` /
        #    `long_open_interest_chg` / `rank` / `symbol`)⇒ 下面的 dict 展平分支与
        #    数值清洗、单行 savepoint 全部原样复用,零新表零新 job。
        #    25 个合约 × 21 行;`rank=999` 是**合计行**(会员名为 null)——
        #    被下面 `if long_party and ...` 的守卫自动跳过,不会造出一个叫 null 的会员。
        exchanges: list[tuple[str, str, dict[str, Any]]] = [
            ("DCE", "futures_dce_position_rank", {"date": today_str}),
            ("CZCE", "get_rank_table_czce", {}),
            ("SHFE", "get_shfe_rank_table", {}),
            ("CFFEX", "get_cffex_rank_table", {"date": today_str}),
        ]
        if only:
            exchanges = [e for e in exchanges if e[0] in only]
        for exchange, fn, fn_kwargs in exchanges:
            try:
                d = _ak_call_with_zip_retry(fn, **fn_kwargs)
                # CZCE 返 dict · 展平
                if isinstance(d, dict):
                    records_list: list[dict[str, Any]] = []
                    for _sym, _df in d.items():
                        if _df is not None and len(_df) > 0:
                            records_list.extend(_df.to_dict("records"))
                    records = records_list
                else:
                    records = df_to_records(d)
                with db_session() as conn:
                    for r in records:
                        symbol = r.get("symbol") or r.get("品种") or r.get("variety")
                        rank_raw = r.get("rank") or r.get("名次") or r.get("排名")
                        if not symbol or rank_raw is None:
                            continue
                        try:
                            rank = int(rank_raw)
                        except (TypeError, ValueError):
                            continue
                        # L-D-43 简化:同 rank 真展开多头 + 空头 2 行(rank+100 区分空头)
                        long_party = r.get("long_party_name") or r.get("会员简称") or r.get("公司")
                        # DEC-122 批5-5 · 数值清洗(逗号串/溢出 → None 跳行)
                        long_oi = _clean_oi(r.get("long_open_interest") or r.get("多头持仓") or 0)
                        long_chg = _clean_oi(
                            r.get("long_open_interest_chg") or r.get("多头变化") or 0
                        )
                        short_party = r.get("short_party_name")
                        short_oi = _clean_oi(r.get("short_open_interest") or r.get("空头持仓") or 0)
                        short_chg = _clean_oi(
                            r.get("short_open_interest_chg") or r.get("空头变化") or 0
                        )

                        # DEC-122 审计 P3 修 · 坏数据丢行可见性(对齐 savepoint skip 必 log 范式)
                        if (long_party and (long_oi is None or long_chg is None)) or (
                            short_party and (short_oi is None or short_chg is None)
                        ):
                            logger.warning(
                                f"{exchange} rank row 数值清洗失败丢行 · {symbol} rank={rank} · "
                                f"long_oi={r.get('long_open_interest') or r.get('多头持仓')!r:.40} "
                                f"short_oi={r.get('short_open_interest') or r.get('空头持仓')!r:.40}"
                            )
                        # 多头行(member_rank = rank · 1-20)· savepoint 隔离(单行坏不毒化整所)
                        if long_party and long_oi is not None and long_chg is not None:
                            try:
                                with conn.transaction():
                                    _cur = conn.execute(
                                        """
                                        INSERT INTO futures_position_rank_archive
                                        (date, exchange, symbol, member_rank, member_name,
                                         long_position, long_change, short_position, short_change, net_position)
                                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                                        ON CONFLICT (date, exchange, symbol, member_rank) DO NOTHING
                                        """,
                                        (
                                            today,
                                            exchange,
                                            symbol,
                                            rank,
                                            str(long_party)[:200],
                                            long_oi,
                                            long_chg,
                                            0,
                                            0,
                                            long_oi,
                                        ),
                                    )
                                # ON CONFLICT 跳过=0(防重跑计数虚报 · 审计修)
                                inserted += _cur.rowcount
                            except Exception as row_e:  # noqa: BLE001 · 单行隔离
                                logger.warning(
                                    f"{exchange} rank row skip · {type(row_e).__name__}: {str(row_e)[:80]}"
                                )
                        # 空头行(member_rank = rank + 100 · 防 UNIQUE 冲突)
                        if short_party and short_oi is not None and short_chg is not None:
                            try:
                                with conn.transaction():
                                    _cur = conn.execute(
                                        """
                                        INSERT INTO futures_position_rank_archive
                                        (date, exchange, symbol, member_rank, member_name,
                                         long_position, long_change, short_position, short_change, net_position)
                                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                                        ON CONFLICT (date, exchange, symbol, member_rank) DO NOTHING
                                        """,
                                        (
                                            today,
                                            exchange,
                                            symbol,
                                            rank + 100,
                                            str(short_party)[:200],
                                            0,
                                            0,
                                            short_oi,
                                            short_chg,
                                            -short_oi,
                                        ),
                                    )
                                # ON CONFLICT 跳过=0(防重跑计数虚报 · 审计修)
                                inserted += _cur.rowcount
                            except Exception as row_e:  # noqa: BLE001 · 单行隔离
                                logger.warning(
                                    f"{exchange} rank row skip · {type(row_e).__name__}: {str(row_e)[:80]}"
                                )
            except Exception as e:
                fail_exchanges.append(exchange)
                logger.warning(f"{exchange} rank failed: {type(e).__name__}: {str(e)[:150]}")
        logger.info(
            f"archive_futures_position_rank · 写入 {inserted} 条 · "
            # 🔴 分母走 len(exchanges) 不写死:B4-5 加 CFFEX 那天,写死的 3 会让
            #    「4 个所成功 3 个」印成「覆盖 3/3 所」= 一句假的全绿(铁律 43.3 同族)
            f"覆盖 {len(exchanges) - len(fail_exchanges)}/{len(exchanges)} 所 · fail={fail_exchanges}"
        )
    except Exception as e:
        logger.warning(f"archive_futures_position_rank · {type(e).__name__}: {str(e)[:200]}")
    return inserted


__all__ = [
    "archive_futures_position_rank",
]
