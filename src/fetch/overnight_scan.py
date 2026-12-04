"""隔夜机会增量扫描(0-LLM · R5-4 · PLAN-2026-08-20 晚1 · 2026-08-21)

## 治什么(AUDIT-2026-08-21-round5-final-sweep §R5-4)

哨兵四类白名单全是**否决**;公司公告与快讯高峰 19-23 点,20:08 证据包 build 之后的
晚间利好**当晚庭看不见、次晨哨兵只管否决** ⇒ 池内票的晚间利好要等 24h 后的下一庭。
镜像 R1「风险侧活、机会侧死」到隔夜窗。

## 怎么治

每交易日 **06:50**(哨兵 07:30 前 · DEC-218 D1)扫 `cls_telegraph` 隔夜窗(上一收盘 15:00 → 今晨):
- **匹配面** = 持仓 ∪ 候选池(matched_codes 命中)· 复用 catalyst 关键词分级
  (`config/intraday_catalyst_keywords.yaml` 单一词表 · high/mid/exclude 同判)
- 另收全市场 **tier=high 无码线索**(题材级 · ≤10 条)
- 写 `intraday_analysis(task_id='overnight_opportunity_scan', category='news')`
  → 哨兵 spec「隔夜机会增量」段读它 → 卡一新增区(信息面供 09:15-09:25 ad-hoc)

## 边界(红线 8 合规 · 与 catalyst feed 同类)

纯关键词粗筛 L1 事实行,**不产生新判断、不新增裁决权、不推卡**(卡面由哨兵 LLM 渲染
进卡一)。数据源如实标注:`cls_telegraph` = 中文 7x24 快讯 + 路透 / 彭博外媒(DEC-230 §4 / §6.23 ·
重要公告的快讯转播),不是交易所公告全量 —— 全量公告源是后续增强项,本 v0 是它的真子集(铁律 41.2)。

⚠️ PLAN-2026-08-20 §晚1 · 重大变更需用户当场拍板
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.fetch.telegraph_roles import load_names, role_suffix
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 无码题材线索上限(防爆量 · 与 catalyst feed _CATALYST_FEED_MAX 同量级)
_CODELESS_MAX = 10
#: 有码命中上限
_SCAN_MAX = 30


def _watch_codes() -> set[str]:
    """扫描面 = 持仓 ∪ 候选池(R5-4 原文口径)· 失败返空集(降级只收无码线索)."""
    codes: set[str] = set()
    try:
        with db_session() as conn:
            with conn.execute("SELECT code FROM holdings WHERE closed_at IS NULL") as cur:
                codes |= {str(r["code"] if isinstance(r, dict) else r[0]) for r in cur.fetchall()}
            with conn.execute("SELECT code FROM candidate_pool WHERE removed_at IS NULL") as cur:
                codes |= {str(r["code"] if isinstance(r, dict) else r[0]) for r in cur.fetchall()}
    except Exception as e:  # noqa: BLE001 · 降级不崩(无码线索仍产出)
        logger.warning(f"overnight_scan · 扫描面查询失败(降级)· {type(e).__name__}: {e}")
    return codes


#: 隔夜窗回看交易日的最多自然日数(春节最长休市 11 天 · 取 30 = 足够且不无限)
_WINDOW_LOOKBACK_MAX_DAYS = 30
#: 日历不可用时的退路宽度(覆盖最长休市 11 天 · 与 `readiness_sentinel_job._WINDOW_FALLBACK_DAYS` 同值)
_WINDOW_FALLBACK_DAYS = 14


def _overnight_window_start(now: datetime) -> datetime:
    """隔夜窗起点 = 上一交易日 15:00(北京)· 周一晨covers整个周末(周五 15:00 起).

    简化实现:回退 1-4 天找最近的「日历上一天 15:00」,再靠 created_at 窗保证不漏 ——
    非交易日 job 本身不 fire(trading_day_only),周一 fire 时窗起点取上周五 15:00。
    """
    from src.calendar import trade_calendar as tc

    d = now.date() - timedelta(days=1)
    try:
        if not tc._CALENDAR_IN_MEMORY:
            tc.load_calendar_into_memory([now.year, now.year - 1])
        # 🔴 2026-09-28(DEC-256):原回看 7 天 —— 春节休市 11 个自然日(2024 / 2026 / 2027 · `config/trade_calendar_*.yaml`)
        #    会停在假期里,窗起点落在节中 ⇒ 节前最后交易日 15:00 之后的公告整段在窗外;回看放到 30 天,找不到按失败处理。
        for _ in range(_WINDOW_LOOKBACK_MAX_DAYS):
            if tc.is_trading_day(d):
                break
            d -= timedelta(days=1)
        else:
            raise LookupError(f"{_WINDOW_LOOKBACK_MAX_DAYS} 天内找不到交易日")
    except Exception as e:  # noqa: BLE001 · 日历失败 ⇒ 退宽窗(宁多勿漏)
        # 🔴 2026-09-28(DEC-256):原退回「昨日 15:00」—— 周一 / 节后首日它比真隔夜窗**窄**,与注释「宁多勿漏」相反;
        #    当年 09:00 机械放行档(`council_watchdog` · DEC-338 已退役)也用这个窗,窄了 = 漏看利空还放行。
        d = now.date() - timedelta(days=_WINDOW_FALLBACK_DAYS)
        logger.warning(
            f"overnight_scan · 交易日历失败 · 退 {_WINDOW_FALLBACK_DAYS} 天宽窗(宁多勿漏)· {type(e).__name__}: {e}"
        )
    return datetime.combine(d, datetime.min.time(), tzinfo=now.tzinfo).replace(hour=15)


def run_overnight_scan(now: datetime | None = None) -> dict[str, Any]:
    """主流程 · 返回如实计数(哨兵读 PG 行,本函数不推卡)."""
    # 复用 catalyst 单一词表与分级纯函数(同一利好语义 · 不另立第二份词表)
    from src.scheduler.trigger_scan_job import _classify_catalyst, _load_catalyst_keywords

    n = now or now_cn()
    since = _overnight_window_start(n)
    kw = _load_catalyst_keywords()
    if not (kw["high"] or kw["mid"]):
        logger.warning("overnight_scan · 关键词库为空 · 跳过")
        return {"fetched": 0, "skipped_reason": "empty-keyword-lib"}

    try:
        with (
            db_session() as conn,
            conn.execute(
                # 到达时刻口径(created_at)· 与盘中 feed 同一治本(外媒到达延迟 p50≈32min);
                # 隔夜窗本身就是「昨收后」,发布限龄取窗起点(旧闻天然被窗排除)
                "SELECT publish_ts, title, content, matched_codes, source FROM cls_telegraph "
                "WHERE created_at >= %(since)s AND publish_ts >= %(since)s "
                "ORDER BY publish_ts DESC",
                {"since": since},
            ) as cur,
        ):
            rows = [dict(r) for r in cur.fetchall()]
            # AUDIT-2026-09-16 N1(`#647`):取真名,用来判「主体 / 被提及」并印进标题后缀
            names = load_names(conn, [c for r in rows for c in (r.get("matched_codes") or [])])
    except Exception as e:  # noqa: BLE001
        logger.error(f"overnight_scan · 读 cls_telegraph 失败 · {type(e).__name__}: {e}")
        return {"fetched": 0, "error": str(e)[:200]}

    from src.core.news_bilingual import foreign_codeless_ok, match_text
    from src.fetch.news_entities import foreign_title_codes

    watch = _watch_codes()
    by_code: dict[str, dict[str, Any]] = {}
    codeless: list[dict[str, Any]] = []
    for r in rows:
        # 🔴 DEC-230 §6.23:外媒行 = 英文原文 + 中文规范词(催化词库是中文)
        text = match_text(r.get("title"), r.get("content"), r.get("source"))
        tier, hits = _classify_catalyst(text, kw)
        if tier is None:
            continue
        mc = [str(c) for c in (r.get("matched_codes") or [])]
        codes_in = [c for c in mc if c in watch]
        en_subjects = foreign_title_codes(r.get("source"), r.get("title"))
        if codes_in:
            title = str(r.get("title") or "")
            for code in codes_in:
                entry = by_code.setdefault(
                    str(code),
                    {
                        "code": str(code),
                        "tier": tier,
                        "keywords": set(),
                        "titles": [],
                        # 🔴 N1:这只票在命中的快讯里**一次都不是主体** ⇒ 卡一写「被提及」,
                        #    禁把快讯主体的叙事写到它头上(600547 ≠ 森合高科)
                        "mention_only": True,
                    },
                )
                if tier == "high":
                    entry["tier"] = "high"
                entry["keywords"].update(hits)
                suffix = role_suffix(code, mc, title=title, names=names, en_title_codes=en_subjects)
                if suffix == "(主体)":
                    entry["mention_only"] = False
                if title:
                    entry["titles"].append(title + suffix)
        elif (
            tier == "high"
            and len(codeless) < _CODELESS_MAX
            and foreign_codeless_ok(r.get("title"), r.get("content"), r.get("source"))
        ):
            codeless.append({"title": str(r.get("title") or ""), "keywords": sorted(hits)})

    if not by_code and not codeless:
        logger.info(f"overnight_scan · 隔夜窗({since:%m-%d %H:%M} 起)无利好命中 · 如实 0")
        return {"fetched": 0, "watch_n": len(watch), "rows_scanned": len(rows)}

    matches = sorted(by_code.values(), key=lambda c: (c["tier"] != "high", -len(c["keywords"])))
    matches = matches[:_SCAN_MAX]
    for m in matches:
        m["keywords"] = sorted(m["keywords"])
        m["titles"] = m["titles"][:3]
    try:
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO intraday_analysis
                    (date, task_id, category, scope, themes, stock_codes,
                     data_layer, analysis_layer, meta_layer, confidence,
                     data_freshness, source_type)
                VALUES (%(date)s, 'overnight_opportunity_scan', 'news', 'global',
                        NULL, %(codes)s, %(data)s, %(analysis)s, %(meta)s,
                        5, 'L2_recent', 'local_fetch')
                """,
                {
                    "date": today_cn(),
                    "codes": Jsonb([m["code"] for m in matches]),
                    "data": Jsonb(
                        {
                            "matches": matches,
                            "codeless_leads": codeless,
                            "window_start": since.isoformat(),
                        }
                    ),
                    "analysis": Jsonb(
                        {
                            "match_count": len(matches),
                            "high_tier_codes": [m["code"] for m in matches if m["tier"] == "high"],
                            "codeless_lead_count": len(codeless),
                            "watch_n": len(watch),
                        }
                    ),
                    "meta": Jsonb(
                        {
                            "version": "v1",
                            "plan": "PLAN-2026-08-20 R5-4",
                            "purpose": "隔夜机会增量 0-LLM 粗筛 · 哨兵卡一「隔夜机会」段唯一数据源",
                            "semantics": (
                                "关键词分级 L1 事实行 · 非利好判定 · 不新增裁决权;"
                                "源=cls_telegraph 快讯库(中文 7x24 快讯 + 路透 / 彭博外媒 · "
                                "重要公告快讯转播 · 非交易所公告全量)"
                            ),
                        }
                    ),
                },
            )
    except Exception as e:  # noqa: BLE001
        logger.error(f"overnight_scan · 写 intraday_analysis 失败 · {type(e).__name__}: {e}")
        return {"fetched": len(matches), "pg_insert_failed": True}

    logger.info(
        f"overnight_scan ok · 窗起 {since:%m-%d %H:%M} · 扫 {len(rows)} 条快讯 · "
        f"命中 {len(matches)} 码(high {sum(1 for m in matches if m['tier'] == 'high')})· "
        f"无码线索 {len(codeless)}"
    )
    return {
        "fetched": len(matches),
        "codeless": len(codeless),
        "rows_scanned": len(rows),
        "watch_n": len(watch),
    }


@scheduled_job(
    trigger="cron",
    operation="overnight_opportunity_scan",
    trading_day_only=True,
    # DEC-218 D1(2026-09-04):哨兵 07:30 起 ⇒ 06:05 → 06:50(仍在哨兵前供数)
    hour=6,
    minute=50,
    day_of_week="mon-fri",
)
def job_overnight_opportunity_scan() -> dict[str, Any]:
    """北京 06:50(DEC-218 D1)· 隔夜机会增量扫描(哨兵 07:30 fire 前供数)."""
    return run_overnight_scan()


__all__ = ["job_overnight_opportunity_scan", "run_overnight_scan"]
