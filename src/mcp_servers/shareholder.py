"""shareholder-mcp · 股东结构 MCP Server(Top-Tier-Audit v3 钦定 2026-05-05)

3 业务工具(+ health_ping):

| 工具 | 数据源 | 用途 |
|---|---|---|
| get_actual_controller | AKShare stock_zh_a_gdhs + stock_main_stock_holder | 实控人 + 大股东 |
| get_insider_trades | PG insider_trades_history(沪深主源 · 17:40 东财股东增减持为底 + tushare 头源 · 董监高个人变动覆盖不全)+ AKShare stock_share_hold_change_bse(北交所补) | 股东 / 高管增减持披露 |
| get_share_pledge_status | AKShare stock_gpzy_pledge_ratio_em | 控股股东质押状态 |

哲学层第 8 条钦定:
- 实控人变更 = 股权结构剧变 · 注入 / 借壳 / 转型预期(王亚伟题材识别)
- 高管增减持 = Phil Fisher scuttlebutt · 段永平能力圈
- 控股股东质押 >70% = 暗雷预警(段永平防御 · 2018-19 质押爆仓潮)

跟 Hook_4(高管增减持)+ Hook_67(股权激励行权)+ Hook_68(质押)+ Skill 19 management eval 配套

⚠️ 2026-06-01 治本(evening 1h 卡死根因)· 见本文件 BOUNDED + CACHE 段:
2026-06-01 evening_recommendation task 跑 ~1h · 唯一根因 get_actual_controller 单工具
撞 AKShare 慢端点 · 单调 ~60s(骑 MCP client 60s timeout · 本身无上限 / 无缓存 /
无熔断)· sub-agent 连撞 20 次 × ~60s ≈ 33 分钟拖死整个 task。三层治本:
(1) 有界墙钟:每次上游调用套 ~13s 上限(call_with_timeout · ThreadPoolExecutor ·
    DEC-101 钦定 FastMCP worker thread 跑 handler · signal-based timeout 不可用)·
(2) 当日缓存:实控人/股东/质押 盘中近静态 · 按 (tool, code, 当日) 缓存 live 结果 ·
(3) 负缓存:某 code 当日超时一次 → 当日后续直接快速返回 partial/no_data · 不再起僵尸线程
    (治本 20× retry storm)· data_quality_tag 显式告诉下游 LLM"上游暂慢 · 用部分数据继续 · 别重试"。

⚠️ 2026-06-01 DEC-105 深治本(换源 ·用户拍板"只接质押")· 见 _fetch_pledge_stat_tushare 段:
DEC-104(3)只防卡死(失败快返)未治数据(akshare 慢端点 → 质押数据缺失降级)。深治本 = 换
可靠源真拿数据。真测(2026-06-01)tushare pledge_stat **1 调用拉全市场 1062 行 · 新鲜到 T-1 ·
零反爬** → get_share_pledge_status 改 **tushare primary(全市场 1/日缓存)+ akshare
fallback + 保留 (1)(2)(3) 超时/缓存兜底**。实控人/大股东 holder 类 tushare 限速 1 次/分钟
(不接 · 维持 DEC-104 超时降级)· get_insider_trades tushare 无北交所对口接口(不接)。

⚠️ ~~pledge_stat 限速 1 次/小时~~ **2026-08-16 真测推翻**:连续 6 次调用全部成功 · 耗时 5.4s
(同轮另有 ~9 次分散调用亦全成功)⇒ **1 次/小时这个前提不成立**,不知是当初测错还是权限变了。
保留 1/日缓存(它本来就该有:全市场一次返完,重复调没有收益),但**不要再拿这条限速当设计约束**
—— 它曾被用来论证「只能全市场缓存、不能按 code 取」。降级路径 pledge_tushare_dead 不变
(失败仍走 akshare · graceful · 同 DEC-104 兜底)· 详 docs/decisions/DEC-105-*.md §4。
🔑 方法论:「拿不到 / 只能等 / 已封 / 限速」一律**先真调再当前提**(本项目已翻过 0816M/0816N/
0815V 三条同型过期前提)。
⭐ 2026-08-16 起当期质押快照**已落 PG `pledge_stat_weekly`**(周频 · yaml 管线 evening 槽),
0-LLM job 一律读表不发 HTTP;本 MCP 仍是 ad-hoc 通道与 akshare 兜底的宿主。

⚠️ DEC-161 G4 深治本(2026-07-11 ·用户拍板 · 体检修复批)· 见 get_insider_trades 段:
原 get_insider_trades **单源 AKShare stock_share_hold_change_bse(北交所专源)**三缺陷:
(1) 沪深 code 送北交所专源 **必 KeyError 崩溃**(2026-07-11 live probe 复现 symbol='XXXXXX'→KeyError ·
    上周 41 次失败无告警);(2) days 只 `records[:days]` 切**条数**不按日期过滤(days=30 却返 2023 记录);
(3) 返回**中文列名**(代码/姓名/职务/变动日期…)与文档英文 schema 不符。治本三管齐下:
- **主源换 PG insider_trades_history**(DEC-070 P0.6 · 17:40 写:东财「股东增减持」报表 ak.stock_ggcg_em '全部'
  为底 + 2026-09-10 起 tushare stk_holdertrade 头源)· 沪深 code 不再送北交所专源 → 根除 KeyError;
  ⚠️ 该表对董监高个人变动覆盖不全(ISSUE-0822B)⇒ PG 返空不是「无增减持」,读法见工具 description;
- **北交所补源**:ggcg_em 主源仅 83/43/87 老码段不含北交所(920 新码段主源已覆盖 · DEC-162 P3-5·
  DEC-105 tushare 亦无北交所对口)· 北交所 code(4/8/92 开头)老码段 PG 空时回落
  stock_share_hold_change_bse(北交所专源 · 保留 DEC-104 有界墙钟 + 负缓存防卡死)·
  并精确 code 过滤(松散 symbol 过滤会返他股)+ 按 变动日期 过滤 + 中文列→英文映射;
- **days 语义修**:PG/bse 两路径均按**记录日期 ≥ 北京今日-days** 过滤(非切条数);
- **列名对齐**:两源统一映射英文 schema(disclosure_date/officer_name/officer_role/direction/…)。
详见 docs/proposals/DEC-161-PLAN-execution-conversion-overhaul-2026-07-11.md §14.2 G4。
"""

from __future__ import annotations

from datetime import date as _date
from datetime import datetime, timedelta
from typing import Any

from mcp.server.fastmcp import FastMCP

from src.core.exceptions import AKShareError, DataSourceError, TushareError
from src.core.logging import get_logger
from src.core.secrets import get_secret

# 2026-06-28 搬家海外(UTC+10)· 裸date/now→北京口径 防OS时区/DST偏移(DEC-047)
from src.core.time_utils import now_cn
from src.mcp_servers._code_param import Code
from src.mcp_servers._helpers import (
    DataSourceTimeoutError,
    ak_call,
    call_with_timeout,
    df_to_records,
    safe_float,
    to_iso,
)
from src.mcp_shared import make_mcp_server, wrap_data_source_error

logger = get_logger("mcp")

# ⚠️ 2026-06-01 治本(evening 1h 卡死根因)· 单次上游调用墙钟上限(秒)
# 13s « MCP client 60s timeout · handler 快速返回 · 上游慢端点不再骑 60s 拖死。
# 测试用 monkeypatch 此模块级常量传更小值(0.2s)保证 deterministic + fast。
_BOUNDED_TIMEOUT_S = 13.0


def _today_cn() -> str:
    """当日 YYYY-MM-DD · 缓存 key 用。

    ⚠️ datetime.now() 在常规运行时可用(仅 Workflow-script 沙箱禁用)· shareholder MCP
    handler 是常规进程代码 · 直接调即可。
    """
    # 2026-06-28 搬家海外(UTC+10)· 裸date/now→北京口径 防OS时区/DST偏移(DEC-047)
    return now_cn().strftime("%Y-%m-%d")


# ────────────────────────────────────────────────────────────
# ⚠️ DEC-105(2026-06-01)· 质押数据 tushare primary 治本助手(深换源)
# ────────────────────────────────────────────────────────────


def _fetch_pledge_stat_tushare() -> list[dict[str, Any]]:
    """tushare pro.pledge_stat() 拉全市场质押统计 · 返 records(失败抛 TushareError)。

    ⚠️ DEC-105(2026-06-01)· 全市场 **1 调用**(真测 1062 行 · 新鲜到 T-1 · 零反爬)·
    调用方按 day 缓存复用 → 同 code/全市场当日只调 1 次 · 彻底绕开 akshare 慢端点。
    ⚠️ ~~限速 1 次/小时~~ **2026-08-16 真测推翻**(连续 6 次全成功 · 5.4s)· 保留 1/日缓存
    (全市场一次返完,重复调无收益),但别再拿限速当设计约束。失败仍抛 TushareError →
    调用方走 akshare fallback(graceful)。
    lazy import(tushare 重 · stdio MCP 进程按需)· monkeypatch 本函数做单测(不真连 tushare)。
    """
    try:
        from src.fetch.tushare_endpoint import pro_api

        pro = pro_api(get_secret("tushare_token"))
        df = pro.pledge_stat()
    except Exception as e:  # noqa: BLE001 · 统一转 TushareError(→ DataSourceError · 被 fallback 接住)
        raise TushareError(
            component="mcp/shareholder",
            operation="pledge_stat_tushare",
            root_cause=f"{type(e).__name__}: {e!s:.200}",
        ) from e
    return df_to_records(df)


def _tushare_date_to_iso(v: Any) -> str:
    """tushare end_date '20260331'(YYYYMMDD)→ '2026-03-31' · 其它格式回落 to_iso。"""
    s = str(v)
    if len(s) == 8 and s.isdigit():
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return to_iso(v)


def _pledge_warning_level(pledge_pct: float) -> str:
    """质押比例(占总股本 %)→ 4 档预警(段永平暗雷防御 · 同 akshare 阈值)。"""
    if pledge_pct > 70:
        return "危险"
    if pledge_pct > 50:
        return "警告"
    if pledge_pct > 30:
        return "关注"
    return "安全"


def _largest_holder_pledge(code: str) -> dict[str, Any]:
    """tushare pledge_detail → 最大持股方的最新公告行 质押总数 ÷ 持股总数(持股口径 · 平仓风险看这个).

    取不到 ⇒ 三键 None(不编造)。与 `total_pledge_pct`(总股本口径 · pledge_stat)是两个量,并排给。
    """
    out: dict[str, Any] = {
        "controller_pledge_pct": None,
        "controller_pledge_holder": None,
        "controller_pledge_basis": "tushare pledge_detail 最新公告行 · 最大持股方 · 质押总数÷持股总数(持股口径)",
    }
    try:
        from src.fetch.tushare_pledge_holder import holder_latest_rows, to_ts_code

        rows = holder_latest_rows(_ensure_pro_client(), to_ts_code(code))
    except Exception as e:  # noqa: BLE001 · 取不到如实空
        logger.info(
            f"get_share_pledge_status · pledge_detail 持股口径取不到 · {type(e).__name__}: {e!s:.100}"
        )
        return out
    if not rows:
        return out
    top = max(rows, key=lambda r: float(r.get("holding_amount") or 0.0))
    pct = top.get("pledge_pct_of_holder")
    out["controller_pledge_pct"] = round(float(pct), 2) if pct is not None else None
    out["controller_pledge_holder"] = top.get("holder_name")
    out["controller_pledge_ann_date"] = str(top.get("ann_date") or "")
    return out


def _ensure_pro_client() -> Any:
    from src.fetch.tushare_supplement import _ensure_pro

    return _ensure_pro()


def _extract_pledge_tushare(records: list[dict[str, Any]], code: str) -> dict[str, Any] | None:
    """从 tushare pledge_stat 全市场 records 抽指定 code 最新一期 · 映射 MCP 契约。

    pledge_stat 字段(2026-06-01 真核):ts_code / end_date / pledge_count /
    unrest_pledge / rest_pledge / total_share / pledge_ratio(占总股本 %)。
    ts_code `000001.SZ` → 取前 6 位匹配 6 位 code · 多期取 end_date 最新。
    None = 全市场质押表无此 code(即无当期质押)· 调用方据此返"安全·无质押"。
    """
    matched = [r for r in records if str(r.get("ts_code", ""))[:6] == code]
    if not matched:
        return None
    latest = max(matched, key=lambda r: str(r.get("end_date") or ""))
    pledge_pct = safe_float(latest, "pledge_ratio", 0.0) or 0.0
    end_date = latest.get("end_date")
    return {
        "code": code,
        "name": None,  # pledge_stat 无名称 · 不编造(name verify 走 holdings_read / quote)
        "total_pledge_pct": pledge_pct,
        # 2026-09-23(`#747` ② ·用户拍板事实类用 tushare):持股口径 = pledge_detail 最新公告行 质押总数÷持股总数(最大持股方)
        **_largest_holder_pledge(code),
        "pledge_count": latest.get("pledge_count"),
        "recent_pledge_date": _tushare_date_to_iso(end_date) if end_date else None,
        "warning_level": _pledge_warning_level(pledge_pct),
        "data_quality_tag": "live",
        "_data_source": "tushare_pledge_stat",
    }


def _pledge_none_found_tushare(code: str) -> dict[str, Any]:
    """tushare 全市场质押表可达但无此 code → 即无当期质押(安全)· 真数据非降级。

    pledge_stat 只列有质押的股 · code 不在 = 无质押 = 安全(段永平暗雷防御:无雷)。
    比 akshare 慢端点 no_data 更准 + 不再骑慢端点(深治本核心)。
    """
    return {
        "code": code,
        "name": None,
        "total_pledge_pct": 0.0,
        "controller_pledge_pct": None,
        "pledge_count": 0,
        "recent_pledge_date": None,
        "warning_level": "安全",
        "data_quality_tag": "live",
        "_data_source": "tushare_pledge_stat",
        "_note": "tushare 全市场质押表无此 code · 即无当期质押(安全)",
    }


# ────────────────────────────────────────────────────────────
# ⚠️ DEC-161 G4(2026-07-11)· get_insider_trades 治本助手(PG 主源 + 北交所 bse 补 + 英文 schema)
# ────────────────────────────────────────────────────────────


def _is_bse_code(code: str) -> bool:
    """北交所代码判定(仓内约定:4xx/8xx/92x → .BJ · 同 level2_book/feishu_long_polling)。"""
    return code.startswith(("4", "8")) or code.startswith("92")


def _insider_direction(change_type: Any, change_shares: Any) -> str | None:
    """方向:增持→'buy' / 减持→'sell'。优先 change_type 文本 · 缺失回落 change_shares 符号(负=减持)。"""
    ct = str(change_type or "")
    if "增" in ct:
        return "buy"
    if "减" in ct:
        return "sell"
    v = safe_float({"v": change_shares}, "v")
    if v is None:
        return None
    return "sell" if v < 0 else "buy"


def _to_insider_date(v: Any) -> _date | None:
    """变动日期 → date(datetime/date/pandas Timestamp/str 皆可)· 解析失败返 None(按日期过滤用)。"""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, _date):
        return v
    if hasattr(v, "date"):  # pandas Timestamp
        try:
            return v.date()
        except Exception:  # noqa: BLE001 · 解析失败当作无日期(不阻塞其它记录)
            return None
    try:
        return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _is_empty_payload_error(exc: BaseException) -> bool:
    """判定 AKShare 异常是否为「空/异构 payload」型(非真源故障)。

    ⚠️ DEC-162 P2-14(2026-07-12)· 北交所专源 stock_share_hold_change_bse 对无披露记录
    code 内部选列抛 KeyError(2026-07-11 probe 复现)· ak_call 统一包成 AKShareError。此类
    「空/异构 payload」应按「窗口内无增减持」诚实返 [](契约) · 而非冒泡成 ToolError。
    真源故障(网络/HTTP/超时)不命中本判定 → 仍诚实抛给上层暴露(不伪造空)。
    识别:cause 链含 KeyError/IndexError · 或 root_cause 文本命中列缺失特征(兜底)。
    """
    cause = exc.__cause__
    if isinstance(cause, (KeyError, IndexError)):
        return True
    rc = getattr(exc, "root_cause", "") or ""
    return any(sig in rc for sig in ("KeyError", "IndexError"))


def _map_pg_insider_record(r: dict[str, Any]) -> dict[str, Any]:
    """PG insider_trades_history 行 → get_insider_trades 英文 schema(高管级 · DEC-161 G4)。

    源列(DEC-070 P0.6):announce_date/code/name/holder_name/holder_position/change_type/
    change_shares/change_amount/avg_price/hold_after_shares。
    change_pct/before_/after_holding_pct 源不提供 → 诚实 None(段永平不猜 · 不编造 %)。

    🔴 **单位:`change_shares` / `hold_after_shares` 是「万股」不是「股」**
    (ISSUE-0817M · 2026-08-17 实证:601009 江苏交通控股按万股读 = 持股 N 整数)。
    本函数**原样透传不换算** —— 换算会与 `after_holding_shares` 这个英文字段名的字面语义打架,
    且下游若已按万股读会被二次放大。**单位声明写在这里与 MCP description,不做隐式转换。**
    ⚠️ `holder_position` / `change_amount` / `avg_price` 只有 tushare 头源写的行(2026-09-10 起)带值;
    东财那一路的源没有这三列,2026-11-23 起也不再写它们(DEC-339)⇒ 它补的行 `officer_role` / `amount` / `avg_price`
    为 None —— 那不是本函数取不到,是**源就没有**。
    """
    return {
        "disclosure_date": r.get("announce_date"),  # reader 已 ISO 化
        "code": r.get("code"),
        "name": r.get("name"),
        "officer_name": r.get("holder_name"),
        "officer_role": r.get("holder_position") or None,
        "direction": _insider_direction(r.get("change_type"), r.get("change_shares")),
        "change_shares": r.get("change_shares"),
        "change_pct": None,  # 源无占总股本 % · 不编造
        "amount": r.get("change_amount"),
        "avg_price": r.get("avg_price"),
        "before_holding_pct": None,
        "after_holding_pct": None,
        "after_holding_shares": r.get("hold_after_shares"),
        "data_source": "pg_insider_trades_history",
        "data_quality_tag": "live",
    }


def _map_bse_insider_record(r: dict[str, Any]) -> dict[str, Any]:
    """akshare stock_share_hold_change_bse 中文行 → 英文 schema(北交所专源 · DEC-161 G4)。

    真核列(2026-07-11 live probe):代码/简称/姓名/职务/变动日期/变动股数/变动前持股数/
    变动后持股数/变动均价/变动原因。change_pct/before_/after_holding_pct 源不提供 → None。
    ⚠️ change_shares/持股数 为北交所披露原值(通常万股)· 未做单位换算(负面自检登记)。
    """
    return {
        "disclosure_date": to_iso(r.get("变动日期")),
        "code": r.get("代码"),
        "name": r.get("简称"),
        "officer_name": r.get("姓名"),
        "officer_role": r.get("职务") or None,
        "direction": _insider_direction(None, r.get("变动股数")),
        "change_shares": safe_float(r, "变动股数"),
        "change_pct": None,
        "amount": None,  # bse 源无变动金额 · 不编造
        "avg_price": safe_float(r, "变动均价"),
        "before_holding_pct": None,
        "after_holding_pct": None,
        "before_holding_shares": safe_float(r, "变动前持股数"),
        "after_holding_shares": safe_float(r, "变动后持股数"),
        "change_reason": r.get("变动原因"),
        "data_source": "akshare_bse",
        "data_quality_tag": "live",
    }


def register_shareholder_tools(server: FastMCP) -> None:
    # ⚠️ 2026-06-01 治本 · 进程级当日缓存 + 负缓存(闭包内 dict · key=(tool, code, YYYY-MM-DD))
    # 当日缓存:存有真实数据的 live/partial 结果(盘中近静态 · 同 code 当日复用不再调上游)。
    # 负缓存:某 code 当日超时一次 → 记下 · 当日后续快速返回 · 不再起僵尸线程(治本 retry storm)。
    # 跨日 key 不同 → 自然失效 · _prune_other_days 顺手清掉非当日 key 防长跑进程内存无界增长。
    # 放闭包(非模块顶)· 进程内 server 只 build 一次 → 等价进程级缓存 · 且每次 build 自然
    # 隔离(测试每个 case 起新 server = 干净缓存 · 不跨 case 污染)· 优于模块级全局 dict。
    day_cache: dict[tuple[str, str, str], dict[str, Any]] = {}
    neg_cache: dict[tuple[str, str, str], str] = {}
    # ⚠️ DEC-105(2026-06-01)· 质押全市场 tushare 缓存(key=当日 YYYY-MM-DD)·
    # pledge_stat 1 调用拉全市场 → 当日所有 code 复用同一份(只调上游 1 次)。
    # pledge_tushare_dead:某日 tushare 全市场拉取超时/失败 → 当日后续直接走 akshare(不再重撞)。
    pledge_market_cache: dict[str, list[dict[str, Any]]] = {}
    pledge_tushare_dead: set[str] = set()

    def _prune_other_days(day: str) -> None:
        """顺手丢掉非当日 key · 防长跑 MCP 进程内存无界增长(成本极低 · O(n) 偶发)。"""
        for cache in (day_cache, neg_cache):
            stale = [k for k in cache if k[2] != day]
            for k in stale:
                del cache[k]
        # DEC-105 · 质押全市场缓存 + dead 标记同样按日清理(key=YYYY-MM-DD)
        for pk in [pk for pk in pledge_market_cache if pk != day]:
            del pledge_market_cache[pk]
        # DEC-173 批4 B4 · 实控人当日缓存(模块级 · 同样按日清)
        for ck in [ck for ck in _controller_day_cache if ck[1] != day]:
            del _controller_day_cache[ck]
        pledge_tushare_dead.intersection_update({day})

    @server.tool(
        name="get_actual_controller",
        description=(
            "获取个股实控人 + 大股东结构。 code 6 位股票代码。 返回 dict · 字段 code / name / actual_controller(实控人名)/ "
            "controller_type(问财原文 · 如「地方国有企业」/「个人」)/ controller_holding_pct / "
            "controlling_shareholder(控股股东)/ controller_source / controller_status / "
            "top10_shareholders(list[dict] · 含 name/holding_pct/holding_change_qoq)/ "
            "institutional_holding_pct / freefloat_pct。 实控人三字段(actual_controller / controller_type / "
            "controller_holding_pct)来自 iFinD 问财独立上游(DEC-173 批4 B4);top10_shareholders / 户数来自 "
            "AKShare(该两源不含实控人)。 `controller_status='unavailable_this_call'` = 本次没取到,**不等于「无实际控制人」**;"
            "禁止拿 top10 第一名冒充实控人(推导值冒充真值)。 用途:实控人变更核对 · 股东结构。"
        ),
    )
    @wrap_data_source_error(component="mcp/shareholder", operation="get_actual_controller")
    def get_actual_controller(code: Code) -> dict[str, Any]:
        if not code or len(code) < 6:
            raise DataSourceError(
                component="mcp/shareholder",
                operation="get_actual_controller",
                root_cause=f"code {code!r} 非法",
            )
        # 大股东户数变动 · DEC-067 audit 漏洞 #3 真治本:加 backend chain
        # ⚠️ 局部 import(保留原范式)· 让 test monkeypatch src.mcp_servers._helpers.ak_call_with_chain 生效
        from src.mcp_servers._helpers import ak_call_with_chain

        day = _today_cn()
        _prune_other_days(day)
        cache_key = ("get_actual_controller", code, day)
        # ⚠️ 2026-06-01 治本:① 当日缓存命中 → 直接复用(盘中近静态 · 不再调上游)
        cached = day_cache.get(cache_key)
        if cached is not None:
            return dict(cached)
        # ⚠️ 2026-06-01 治本:② 负缓存命中(此 code 当日已超时过)→ 快速返回 · 不再起僵尸线程
        if cache_key in neg_cache:
            return _actual_controller_slow_response(code, neg_cache[cache_key])

        # 批 4 P1-2/P1-3(2026-05-30 · DEC-008 · 哲学第 7):双源(户数 chain + 十大股东)各自
        # best-effort · 删 outer catch-all stub。两源都失败(上游总挂)→ 抛 DataSourceError
        # 诚实抛错 · 不吞成 stub 伪造"无股东信息"。仅 1 源失败仍返已得 + _data_status 部分降级
        # 标记(_data_status 软降级范式 · 部分源失败不冒充 live · 防误导下游 LLM)。
        # ⚠️ 2026-06-01 治本:每源套有界墙钟 · 区分"超时拖死"(DataSourceTimeoutError)和"上游正常报错"。
        gdhs_records: list[dict[str, Any]] = []
        holders_records: list[dict[str, Any]] = []
        gdhs_failed = False
        holders_failed = False
        any_timeout = False
        try:
            gdhs_df = call_with_timeout(
                lambda: ak_call_with_chain(
                    chain=[
                        ("stock_zh_a_gdhs", {"symbol": code}),
                        ("stock_zh_a_gdhs_detail_em", {"symbol": code}),
                    ],
                    component="mcp/shareholder",
                ),
                timeout_s=_BOUNDED_TIMEOUT_S,
                component="mcp/shareholder",
                operation="get_actual_controller_gdhs",
            )
            gdhs_records = df_to_records(gdhs_df)
        except DataSourceTimeoutError:
            gdhs_failed = True
            any_timeout = True
        except DataSourceError:
            gdhs_failed = True
        # 十大股东
        try:
            holders_df = call_with_timeout(
                lambda: ak_call("stock_main_stock_holder", stock=code),
                timeout_s=_BOUNDED_TIMEOUT_S,
                component="mcp/shareholder",
                operation="get_actual_controller_holders",
            )
            holders_records = df_to_records(holders_df)
        except DataSourceTimeoutError:
            holders_failed = True
            any_timeout = True
        except DataSourceError:
            holders_failed = True

        if gdhs_failed and holders_failed:
            # ⚠️ 2026-06-01 治本:双源都失败时区分两种语义 —
            # (a) 含超时 → 上游"暂慢"(非真空)· 负缓存 + 快速返回 partial · 不抛(否则 sub-agent
            #     重试再撞慢端点 = 20× retry storm 复现)。
            # (b) 纯正常报错(无超时)→ 保留批 4 诚实契约:抛 DataSourceError · 不吞成 stub。
            if any_timeout:
                neg_cache[cache_key] = "upstream_timeout"
                logger.warning(
                    "get_actual_controller 双源含超时 · 负缓存登记 + 快速降级返回 · "
                    f"code={code} day={day}(治本 evening 1h 卡死 · 不重试)"
                )
                return _actual_controller_slow_response(code, "upstream_timeout")
            raise DataSourceError(
                component="mcp/shareholder",
                operation="get_actual_controller",
                root_cause=f"code={code} 双源(gdhs chain + 十大股东)全部失败 · 上游总挂(非真空)",
            )

        # 仅 1 源超时(另一源有数据)→ 也登记负缓存(慢源当日大概率持续慢)· 但当前调用已拿到
        # partial 数据 · 优先返回并写当日缓存(下次走当日缓存复用 · 比负缓存空壳更有价值)。
        if any_timeout:
            neg_cache[cache_key] = "upstream_timeout"

        # data_quality_tag 与 _data_status 一致(部分源失败不冒充 live · 防误导下游 LLM)
        if gdhs_failed:
            data_status = "partial_gdhs_timeout" if any_timeout else "partial_gdhs_failed"
            data_quality_tag = "partial"
        elif holders_failed:
            data_status = "partial_holders_timeout" if any_timeout else "partial_holders_failed"
            data_quality_tag = "partial"
        elif holders_records or gdhs_records:
            data_status = "live"
            data_quality_tag = "live"
        else:
            data_status = "no_data"
            data_quality_tag = "no_data"

        # ⚠️ DEC-173 批4 B4(2026-08-08)· 归因订正:台账报「接口超时返空」,真核是
        # **这三个字段一直是硬编码 None** —— 上面两个 akshare 源(股东户数 / 十大股东)
        # 压根不含实控人。铁律14 六步全核后的真源 = iFinD 问财(详 fetch_actual_controller docstring)。
        # 失败退化成 None + 显式 controller_status,**不许拿十大股东第一名冒充实控人**
        # (那是推导值冒充真值 · ISSUE-D 同型错)。
        ctrl = _fetch_controller_bounded(code)
        result: dict[str, Any] = {
            "code": code,
            "name": holders_records[0].get("股票名称") if holders_records else "未知",
            "actual_controller": (ctrl or {}).get("actual_controller"),
            "controller_type": (ctrl or {}).get("controller_type"),
            "controller_holding_pct": (ctrl or {}).get("controller_holding_pct"),
            "controlling_shareholder": (ctrl or {}).get("controlling_shareholder"),
            "controller_source": (ctrl or {}).get("controller_source"),
            "controller_status": "live" if ctrl else "unavailable_this_call",
            "top10_shareholders": holders_records[:10] if holders_records else [],
            "shareholders_count": (gdhs_records[0].get("股东户数") if gdhs_records else None),
            "data_quality_tag": data_quality_tag,
            "_data_status": data_status,
        }
        # ⚠️ 2026-06-01 治本:拿到真实数据(live / partial-含数据)→ 写当日缓存 · 同 code 当日复用
        if holders_records or gdhs_records:
            day_cache[cache_key] = dict(result)
        return result

    @server.tool(
        name="get_insider_trades",
        description=(
            "获取股东 / 高管增减持披露 · days 天回溯(按记录日期过滤 · 非切条数)。 code 6 位股票代码 · days 回溯天数(默认 30 · 上限 365)。 返回 "
            "list[dict](披露日 DESC)· 字段 disclosure_date / code / "
            "name / officer_name / officer_role / direction('buy'/'sell')/ change_shares / "
            "change_pct / amount / avg_price / before_holding_pct / after_holding_pct / "
            "after_holding_shares / data_source。 ⚠️ change_pct/before_/after_holding_pct "
            "当前源不提供(=null · 不编造)· 用 change_shares/avg_price/after_holding_shares 原值(披露原值 · 通常万股 · "
            "未换算)。 数据源:沪深走 PG insider_trades_history(17:40 写:东财「股东增减持」报表为底 + 2026-09-10 起 tushare 近 4 日头源 · "
            "data_source=pg_insider_trades_history)· 北交所(4/8/92 开头)PG 无行时走 AKShare "
            "stock_share_hold_change_bse(data_source=akshare_bse · DEC-161 G4)。"
            " 🪦 沪深 officer_role / amount / avg_price 只由 tushare 头源写的行带值:东财那一路 2026-11-23 起停写这三列"
            "(DEC-339 · 它的源本来就没有这三列 · 只补行)⇒ 它补的行这三个字段为 null · 字段照返 · 历史值照旧。"
            " 🔴 **空 list ≠ 窗口内无增减持**(ISSUE-0822B):那张东财报表以重要股东为主,**董监高个人变动大量不在** ——"
            "002709 在该表只有 2016-11 ~ 2021-01 的大股东行(2026-09-18 现查),而 cninfo 上有 2025-12 / 2026-03 两次董监高减持(登记时核过);"
            "`holder_trade` 里 2026-04-07 ~ 08-31 的高管型(G)增减持,±5 天内在该表找得到的约四分之一(2026-09-18 现查)。"
            "⇒ 下「无减持」结论前同查 query-intraday `query_holder_trade`(股东级含高管型 G · 表内最早 2026-04-07)+ 本 server "
            "`get_holder_transfers` + china-market `search_announcement(code, keyword='减持')`,并注明查了哪几路。"
            " 🔴 **本工具口径不含询价转让 / "
            "协议转让 / 转融通出借**(它们走另一套披露通道)——那恰是大额减持最常用的通道(300776 实控人一次走 11.22 亿,本工具返空)。"
            "做治理/暗雷/实控人套现判断时**必须同时查 `get_holder_transfers`**,否则金额越大越漏(DEC-173 A3)。"
        ),
    )
    @wrap_data_source_error(component="mcp/shareholder", operation="get_insider_trades")
    def get_insider_trades(code: Code, days: int = 30) -> list[dict[str, Any]]:
        if not code or len(code) < 6:
            raise DataSourceError(
                component="mcp/shareholder",
                operation="get_insider_trades",
                root_cause=f"code {code!r} 非法",
            )
        if days <= 0 or days > 365:
            raise DataSourceError(
                component="mcp/shareholder",
                operation="get_insider_trades",
                root_cause=f"days {days} 不在 (0, 365] 范围",
            )
        day = _today_cn()
        _prune_other_days(day)
        # ⚠️ DEC-161 G4(2026-07-11)· 局部 import:① stdio MCP 不 load-time 连 PG ② 测试可 monkeypatch
        from src.db import governance_pg as gov_db

        # ① 主源:PG insider_trades_history(全 A · 17:40 刷新 · 按日期过滤 · 董监高个人变动覆盖不全 ISSUE-0822B)·
        #    治本 KeyError 根因:沪深 code 不再送 akshare 北交所专源(stock_share_hold_change_bse)。
        #    L6/批 4 诚实契约:PG 真挂 → 抛 DataSourceError(wrap→ToolError)· 不吞成 [] 伪造无内部交易。
        try:
            pg_rows = gov_db.query_insider_trades_history(code=code, days_back=days)
        except Exception as e:  # noqa: BLE001 · 统一转 DataSourceError · 诚实抛(不伪造空)
            raise DataSourceError(
                component="mcp/shareholder",
                operation="get_insider_trades",
                root_cause=f"PG insider_trades_history 读取失败 · {type(e).__name__}: {e!s:.150}",
            ) from e
        if pg_rows:
            return [_map_pg_insider_record(r) for r in pg_rows]

        # ② 北交所补源:ggcg_em 主源仅 83/43/87 老码段不含(920 新码段主源已覆盖 · DEC-162 P3-5)·
        #    北交所 code PG 空 → 回落 akshare 北交所专源(有界墙钟 + 负缓存防卡死 DEC-104 ·
        #    精确 code 过滤 + 按日期过滤)。
        if _is_bse_code(code):
            cache_key = ("get_insider_trades_bse", code, day)
            # ⚠️ DEC-162 P3-12(2026-07-12)· 恢复当日正缓存(G4 重写只留负缓存漏了正缓存)·
            # 北交所增减持盘中近静态 · 同 code 当日复用不再撞上游(对齐 get_share_pledge_status)·
            # 存/返副本(list[dict])防调用方 mutate 污染缓存。
            cached = day_cache.get(cache_key)
            if cached is not None:
                return [dict(x) for x in cached.get("rows", [])]
            if cache_key in neg_cache:  # 当日超时过 → 快速返回 · 不再起僵尸线程
                return []
            try:
                df = call_with_timeout(
                    lambda: ak_call("stock_share_hold_change_bse", symbol=code),
                    timeout_s=_BOUNDED_TIMEOUT_S,
                    component="mcp/shareholder",
                    operation="get_insider_trades_bse",
                )
            except DataSourceTimeoutError:
                neg_cache[cache_key] = "upstream_timeout"
                logger.warning(
                    "get_insider_trades 北交所专源超时 · 负缓存 + 快速返回 [] · "
                    f"code={code} day={day}(DEC-104 防卡死 · 不重试)"
                )
                return []
            except AKShareError as e:
                # ⚠️ DEC-162 P2-14(2026-07-12)· 无披露记录 code 时专源内部选列抛 KeyError ·
                # ak_call 包成 AKShareError → 冒泡成 ToolError 会把「源里没有这只的记录」报成源故障。
                # 识别空/异构 payload(KeyError/IndexError 类)→ 返 [](非故障 · 空 ≠ 无增减持,见 description)· 真源故障仍抛。
                if _is_empty_payload_error(e):
                    logger.info(
                        "get_insider_trades 北交所专源无披露记录(空/异构 payload)· 诚实返 [] · "
                        f"code={code}(DEC-162 P2-14 · 非故障)"
                    )
                    day_cache[cache_key] = {
                        "rows": []
                    }  # 空结果也缓存 · 防重复查累积熔断压力(P2-14 补)
                    return []
                raise
            cutoff = now_cn().date() - timedelta(days=days)
            out: list[dict[str, Any]] = []
            for r in df_to_records(df):
                # 松散 symbol 过滤会返他股(2026-07-11 probe:symbol=833171 混返 920571)→ 精确 code
                if str(r.get("代码") or "").zfill(6) != code:
                    continue
                d = _to_insider_date(r.get("变动日期"))  # days 按日期过滤(非切条数)
                if d is not None and d < cutoff:
                    continue
                out.append(_map_bse_insider_record(r))
            # ⚠️ DEC-162 P3-12(2026-07-12)· 按披露日 DESC 排序(对齐 tool description 'DESC' 契约·
            # G4 重写漏了)· disclosure_date 为 ISO 字符串 · None/缺失排最后。
            out.sort(key=lambda x: x.get("disclosure_date") or "", reverse=True)
            day_cache[cache_key] = {"rows": [dict(x) for x in out]}  # 当日正缓存(存副本)
            return out

        # ③ 沪深 PG 可达但无记录 ⇒ [](非故障)· ⚠️ 不等于「窗口内无增减持」:该表对董监高个人变动覆盖不全
        #    (ISSUE-0822B · 读法与补查路径写在 description,LLM 读的是那一份)
        return []

    @server.tool(
        name="get_holder_transfers",
        description=(
            "⭐ **股东转让事件(询价转让 / 协议转让 / 转融通出借 / 权益变动)** · DEC-173 A3 · ISSUE-O 治本。"
            " code 6 位代码(必填)· days 回溯天数(默认 180 · 上限 730)。"
            " 🔴 **这是 get_insider_trades 与 query_holder_trade 两路口径的补集,不是重复**:"
            "询价转让走《计划书→定价情况→结果暨权益变动提示性公告》另一套披露通道,"
            "那两路接口**都查不到**。而它恰是大额减持最常用的通道 —— **金额越大越查不到**"
            "(300776 帝尔激光 2026-07-10 实控人一次走 11.22 亿,两路全空,只能靠翻公告标题捞到)。"
            " ⇒ **做治理维度/暗雷/实控人套现判断时,本工具与 get_insider_trades 必须都查**。"
            " 返回 list[dict] · 字段 code / ann_date / title(公告原标题)/ transfer_type /"
            " stage('plan' 计划书 → 'pricing' 定价 → 'result' 已落袋 → 'review' 券商核查)/"
            " url(恒空:iFinD 公告链接是短时效签名,不存 · 原文走 get_announcement_body)/ change_shares / transfer_price /"
            " is_controller(标题含实控人/控股股东)/ source(`ifind_report_query`)。 title 是 iFinD 原样标题,带「简称:」前缀。"
            " ⚠️ **本工具不返回任何持股百分比,是故意的**:公告里的比例分母会被可转债转股、"
            "股权激励改动(300776 公告写「降至 36.65%」,同分母可比实为 39.8419%→37.8502%,"
            "真实主动减持仅 1.9917pct)—— 要比例请拿 change_shares ÷ 转让时点总股本自己算,禁裸用公告口径。"
            " ⚠️ **空 list ≠ 没发生**:表内最早 **2026-06-24**(更早的转让未回补 · 2026-09-18 现查),"
            "也可能该票不在扫描 universe(持仓∪候选池∪方向 key_stock)"
            "或当轮 iFinD 公告接口读失败。要下「无减持」结论必须另跑一次 search_announcement"
            "(关键词:询价转让 / 权益变动 / 协议转让)做补偿扫描,并在档案里注明这是补偿扫描。"
        ),
    )
    @wrap_data_source_error(component="mcp/shareholder", operation="get_holder_transfers")
    def get_holder_transfers(code: Code, days: int = 180) -> list[dict[str, Any]]:
        if not code or len(code) < 6:
            raise DataSourceError(
                component="mcp/shareholder",
                operation="get_holder_transfers",
                root_cause=f"code {code!r} 非法",
            )
        if days <= 0 or days > 730:
            raise DataSourceError(
                component="mcp/shareholder",
                operation="get_holder_transfers",
                root_cause=f"days {days} 不在 (0, 730] 范围",
            )
        from src.db import governance_pg as gov_db

        try:
            return gov_db.query_holder_transfers(code=code, days_back=days)
        except Exception as e:  # noqa: BLE001 · 诚实抛(不吞成 [] 伪造「无转让」)
            raise DataSourceError(
                component="mcp/shareholder",
                operation="get_holder_transfers",
                root_cause=f"PG holder_transfer_events 读取失败 · {type(e).__name__}: {e!s:.150}",
            ) from e

    @server.tool(
        name="get_share_pledge_status",
        description=(
            "获取控股股东质押状态 · 质押比例 + 质押对象 + 解除日期。 code 6 位股票代码。 返回 dict · 字段 code / name / "
            "total_pledge_pct(占总股本 %)/ controller_pledge_pct(控股股东占持股 %)/ pledge_history(list[dict])/ "
            "warning_level('安全'/'关注'/'警告'/'危险')/ recent_pledge_date。"
            " 🔴 **库里没有平仓线 / 预警线**(三张质押表都没这一列 · warning_level 是按比例分档的四档字,不是价格线)⇒ "
            "返回里 `close_line` 是一格读数格,恒 missing:`not_collected`(没采)· 确知无当期质押时 `not_applicable` —— 不编价位。"
        ),
    )
    @wrap_data_source_error(component="mcp/shareholder", operation="get_share_pledge_status")
    @_with_pledge_close_line
    def get_share_pledge_status(code: Code) -> dict[str, Any]:
        if not code or len(code) < 6:
            raise DataSourceError(
                component="mcp/shareholder",
                operation="get_share_pledge_status",
                root_cause=f"code {code!r} 非法",
            )
        day = _today_cn()
        _prune_other_days(day)
        cache_key = ("get_share_pledge_status", code, day)
        # ⚠️ 2026-06-01 治本:① 当日缓存命中 → 复用
        cached = day_cache.get(cache_key)
        if cached is not None:
            return dict(cached)
        # ⚠️ 2026-06-01 治本:② 负缓存命中 → 快速返回 partial/no_data · 不再起僵尸线程
        if cache_key in neg_cache:
            return _pledge_slow_response(code, neg_cache[cache_key])

        # ⚠️ DEC-105 primary · tushare pledge_stat 全市场 1/日缓存(零反爬零限速 · 真数据)·
        # 当日首调拉全市场(套 13s 墙钟)· 后续 code 复用缓存。可达即按 tushare 应答
        # (命中=真质押 / 未命中=无质押安全)· 不再骑 akshare 慢端点。
        if day not in pledge_tushare_dead:
            market = pledge_market_cache.get(day)
            if market is None:
                try:
                    market = call_with_timeout(
                        _fetch_pledge_stat_tushare,
                        timeout_s=_BOUNDED_TIMEOUT_S,
                        component="mcp/shareholder",
                        operation="get_share_pledge_status_tushare",
                    )
                    pledge_market_cache[day] = market
                except (
                    DataSourceError
                ) as e:  # 含 DataSourceTimeoutError · tushare 当日降级走 akshare
                    pledge_tushare_dead.add(day)
                    market = None
                    logger.warning(
                        "get_share_pledge_status tushare 全市场拉取失败 · 当日降级走 akshare · "
                        f"code={code} {type(e).__name__}: {e!s:.120}"
                    )
            if market is not None:
                target = _extract_pledge_tushare(market, code)
                result = target if target is not None else _pledge_none_found_tushare(code)
                day_cache[cache_key] = dict(result)
                return result

        # ── akshare fallback(既有 stock_gpzy_pledge_ratio_em · DEC-104 13s 超时/负缓存保留)──
        # 批 4 P1-2/P1-3(2026-05-30):删吞错 · AKShareError 冒泡 → ToolError(不伪造 stub)·
        # 可达但 code 不在结果 → no_data( contract ② "可达无记录")
        try:
            df = call_with_timeout(
                lambda: ak_call("stock_gpzy_pledge_ratio_em"),
                timeout_s=_BOUNDED_TIMEOUT_S,
                component="mcp/shareholder",
                operation="get_share_pledge_status",
            )
        except DataSourceTimeoutError:
            neg_cache[cache_key] = "upstream_timeout"
            logger.warning(
                "get_share_pledge_status 上游超时(tushare+akshare)· 负缓存登记 + 快速降级返回 · "
                f"code={code} day={day}(治本 evening 1h 卡死 · 不重试)"
            )
            return _pledge_slow_response(code, "upstream_timeout")
        records = df_to_records(df)
        # 过滤指定 code
        target = next(
            (r for r in records if r.get("code") == code or r.get("股票代码") == code),
            None,
        )
        if target:
            pledge_pct = target.get("质押比例") or target.get("pledge_ratio") or 0
            target["warning_level"] = _pledge_warning_level(pledge_pct)
            target["data_quality_tag"] = "live"
            target["_data_source"] = "akshare_fallback"
            day_cache[cache_key] = dict(target)
            return target
        return {"code": code, "data_quality_tag": "no_data"}


def build_shareholder_server() -> FastMCP:
    """独立进程 builder(DEC-265 批 9 前的 17 进程拓扑 · 测试与回退用)· 工具注册在 `register_shareholder_tools`.

    🔴 DEC-265(2026-10-03):生产进程面已收成 5 个(`src.mcp_servers.CANONICAL_BUILDERS`),本模块的工具由
    合并后的 server 用 `register_*` 注册,**工具名一个不改、只换前缀**;本 builder 不再出现在 `claude_desktop_config.json`。
    """
    server = make_mcp_server(
        name="shareholder-mcp",
        instructions=(
            "股东结构 MCP · 实控人 + 大股东 + 高管增减持 + 控股股东质押 + 股东转让公告。 "
            "实控人 = iFinD 问财 · 股东转让公告 = iFinD 公告(DEC-230 单源);"
            "股东户数 / 十大股东 = AKShare 东财 · 质押 = tushare(当日拉取失败回落 AKShare)· "
            "高管增减持 = PG insider_trades_history(北交所 PG 空时回落 AKShare)—— 这几项按 DEC-230 §8.1 "
            "为**披露事实类**,DEC-230 §9 补记(用户2026-09-23 拍板)定为不换源 · 以各工具返回的数据源字段为准;控股股东质押走 tushare pledge_detail 最新公告行(持股口径 `controller_pledge_pct` · 与总股本口径并排)。"
        ),
    )
    register_shareholder_tools(server)
    return server


def _actual_controller_slow_response(code: str, reason: str) -> dict[str, Any]:
    """get_actual_controller 上游慢/负缓存命中时的快速降级响应。

    ⚠️ 2026-06-01 治本(evening 1h 卡死根因)· data_quality_tag + _data_status + _hint 显式
    告诉下游 LLM:上游暂慢 · 用部分数据继续 · 别重试(治本 20× retry storm)。
    保留 get_actual_controller 既有字段契约(top10_shareholders / shareholders_count 等)。
    """
    # ⚠️ DEC-173 批4 B4:实控人走 iFinD 问财(与这里超时的 AKShare 是两个独立上游)。
    # 🔴 但**本函数必须瞬时返回** —— 它存在的全部意义就是 2026-06-01「evening 跑 1h」的治本:
    # 负缓存命中后不许再碰任何上游,否则 20× retry storm 换个源复活。
    # 故这里**只读当日缓存不发起取数**:主路径今天跑过就有,没跑过就如实标 unavailable。
    ctrl = _controller_day_cache.get((code, _today_cn()))
    return {
        "code": code,
        "name": "未知",
        "actual_controller": (ctrl or {}).get("actual_controller"),
        "controller_type": (ctrl or {}).get("controller_type"),
        "controller_holding_pct": (ctrl or {}).get("controller_holding_pct"),
        "controlling_shareholder": (ctrl or {}).get("controlling_shareholder"),
        "controller_source": (ctrl or {}).get("controller_source"),
        "controller_status": "live" if ctrl else "unavailable_this_call",
        "top10_shareholders": [],
        "shareholders_count": None,
        "data_quality_tag": "partial",
        "_data_status": "partial_upstream_slow",
        "_hint": (
            f"数据源(AKShare 股东接口)当日暂慢/不可用(reason={reason})· 已快速降级返回 · "
            "请用部分数据继续决策 · 不要重试此工具(当日重试仍会慢 · 已负缓存拦截)。"
            + (
                "实控人字段来自当日 iFinD 缓存(独立源)。"
                if ctrl
                else "实控人本次无缓存可用 · 负缓存路径**按设计不取数**(保瞬时返回)。"
            )
        ),
    }


# 实控人当日缓存((code, day) → dict | None)· 与 day_cache 分开:
# 那张缓存的是「整个 get_actual_controller 的 live 结果」,只在两个 AKShare 源成功时才写;
# 实控人是**另一个上游**,AKShare 失败它照样可能有值 —— 混用会让它跟着 AKShare 一起丢。
_controller_day_cache: dict[tuple[str, str], dict[str, Any] | None] = {}


def _fetch_controller_bounded(code: str) -> dict[str, Any] | None:
    """实控人取数(有界墙钟 + 当日缓存 · 任何异常一律退化 None · 绝不阻断主工具)"""
    key = (code, _today_cn())
    if key in _controller_day_cache:
        return _controller_day_cache[key]
    try:
        from src.fetch.ifind_wencai import fetch_actual_controller

        got = call_with_timeout(
            lambda: fetch_actual_controller(code),
            timeout_s=_BOUNDED_TIMEOUT_S,
            component="mcp/shareholder",
            operation="get_actual_controller_ifind",
        )
    except Exception as e:  # noqa: BLE001 · 含 DataSourceTimeoutError · 治理字段拿不到 ≠ 整工具失败
        logger.warning(
            f"actual_controller · iFinD 取数失败 · {code} · {type(e).__name__}: {e!s:.100}"
        )
        # ⚠️ 失败**不写缓存**:写了就等于当日锁死「没有实控人」,而它只是这一次没取到。
        return None
    _controller_day_cache[key] = got
    return got


def _with_pledge_close_line(fn: Any) -> Any:
    """🔴 W1b(2026-11-23 · W0-SPEC §1.10):给 get_share_pledge_status 的每条返回路径(缓存 · tushare · akshare · 慢降级)
    补 `close_line` 一格(只加键 · 库里没有平仓线 ⇒ 恒缺位 · `src/mcp_shared/pledge_cells.py`)."""
    import functools

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        out = fn(*args, **kwargs)
        if isinstance(out, dict):
            from src.mcp_shared.pledge_cells import status_close_line

            out = {**out, "close_line": status_close_line(out)}
        return out

    return wrapper


def _pledge_slow_response(code: str, reason: str) -> dict[str, Any]:
    """get_share_pledge_status 上游慢/负缓存命中时的快速降级响应。

    ⚠️ 2026-06-01 治本(evening 1h 卡死根因)· 显式信号让 LLM proceed 不重试。
    """
    return {
        "code": code,
        "data_quality_tag": "no_data",
        "_data_status": "partial_upstream_slow",
        "_hint": (
            f"质押数据源(AKShare)当日暂慢/不可用(reason={reason})· 已快速降级返回 · "
            "请用部分数据继续 · 不要重试此工具(当日已负缓存拦截)。"
        ),
    }


__all__ = ["register_shareholder_tools", "build_shareholder_server"]
