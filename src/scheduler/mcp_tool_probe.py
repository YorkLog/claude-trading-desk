"""MCP 工具**真调健康**(`pending_work#217` · 2026-08-18)

## 它补的那一层(先读这段,否则会跟已有两层搞混)

系统里原本有三层,而中间是空的:

| 层 | 它证明的 | 它**不**证明的 |
|---|---|---|
| `mcp_health_check`(1min) | server.py 在 + cfg 注册了 + 语法能 parse | 工具调不调得通 |
| `mcp_data_probe`(03:00) | **4 个代表性工具**真能拉到数(DEC-265 起) | 另外 205 个 |
| 契约单测 | 我们的分页/降级逻辑对(`ak_call`/DB 被 monkeypatch) | 「这个工具能用」 |

⇒ `#213`(`get_etf_subscription_flow` 上游死了)可以无限期停在工具面上:
**测试全绿、health_ping 全绿、告警零响**,只有人 ad-hoc 撞上去才知道,
而且**坏了多久无从考证**。本模块就是补这一格:**全量读工具逐个真调一次**。

## 铁律 44 三问(设计前先答,不是跑完再补)

1. **对谁** —— **全部读工具**(210 个里除去写工具)。
   🔴 **不是「只测便宜的那些」**:用户 2026-08-18 说明(略)。按成本裁覆盖面 =
   **专挑最不可能坏、坏了也最不要紧的那批测**,然后管它叫「MCP 健康」。
2. **用来干什么** —— 只答「**这个工具现在调得通吗**」。
   ⛔ 不答「数据对不对」(那是 `verify_data_contracts` / `constants_job` 的活),
   也不答「数据新不新」(那是 `_check_table_freshness`)。**0 行不算坏** ——
   周末查当日龙虎榜本来就该是 0 行。
3. **和什么一起用** —— 18:20 运维日报的一段(红线 9 + DEC-171 决议 7:合并载体不是静默)。
   **不新开告警通道**;只有 `broken` 才拉红。

## 🔴 三条排除,每条写明**排除的理由属于哪一类**

- **写工具**(`record_*`/`manage_*`/`upsert_*` 等 23 个):**按性质排除** ——
  真调会写进决策档案/预案/持仓。与成本无关。
- **缺探针参数**:88 个读工具有必填参数。参数名高度规整
  (`code`/`stock_code`/`symbol`/`ticker`/`variety`/`indicator`/`series_id`),
  故用**参数名 → 规范值**的通用映射,而不是 210 条一对一注册表。
  映射里没有的参数名 ⇒ `skipped(no_probe_arg:<参数名>)` —— **把缺口的名字打出来**,
  下一个人照着补一行就行。
- **计费源轮转**:`level2_book`(iFinD L2)按周轮转而**不是排除**。
  ⚠️ 这一条**不是**「为省配额缩覆盖」,是「监控不许把生产要用的配额烧掉」——
  两者的区别在于:轮转后**覆盖面不变,只是周期变长,而且缺口在表里看得见**(`last_ok_at`)。

## 🔴 三态,skipped 永远不许渲染成 ok

`#217` 自己写的第二个陷阱。本模块的 `summarize()` 把三个数分开返,
`ops_digest` 那一行也分开印 —— **合成一个「N/M 正常」就等于把 skip 洗成 ok**。
"""

from __future__ import annotations

import asyncio
import functools
import importlib
from collections.abc import Callable
from datetime import date as date_type
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.mcp_servers._helpers import no_proxy_env
from src.scheduler.registry import scheduled_job

logger = get_logger("mcp")

#: 写工具前缀 —— **按性质排除**(真调会改系统状态),与成本无关
WRITE_PREFIXES: tuple[str, ...] = (
    "record_",
    "manage_",
    "upsert_",
    "void_",
    "mark_",
    "set_",
    "consume_",
    "claim_",
    "fail_",
    "enqueue_",
    "append_",
    "review_",
    "update_",
    # 2026-10-14(W2-4 交回):`desk_act` / `edit_direction_list_item` / `rule_sector_taxonomy` 三个写工具前缀漏登 ——
    #   此前没被真调只因必填参数(op / field / anchor_code)恰好不在 PROBE_ARGS;下面另按「住在写口进程」兜底
    "desk_",
    "edit_",
    "rule_",
)

#: 唯一写口进程(DEC-265 · `CANONICAL_BUILDERS` 的 key)· 它上面除存活探针外**全是写工具** ——
#: 按「住在哪」判是性质判据,前缀表只是第二道(新写工具起了个不带写前缀的名字,前缀表就漏)
WRITE_SERVER = "record_decision"
_READ_ONLY_IN_WRITE_SERVER = frozenset({"health_ping"})

#: 参数名 → 探针规范值。
#: 🔴 选值原则:**流动性最好、最不可能停牌退市的标的** —— 探针失败要能归因到「工具坏了」,
#:    而不是「这只票今天没数据」。000001 平安银行 / IF0 期指主连 / AAPL 都是这个理由。
PROBE_ARGS: dict[str, Any] = {
    "code": "000001",
    "stock_code": "000001",
    "a_code": "000001",
    "symbol": "IF0",
    "ticker": "AAPL",
    "variety": "CU",
    "indicator": "CPI",
    "series_id": "DGS10",
    "sector_name": "半导体",
    "contract_code": "510050C2609M03000",
    "start": "2026-08-01",
    "end": "2026-08-15",
    # 2026-10-14(监控会话):以下 6 个参数名此前缺映射 ⇒ 19 个读工具天天 `skipped(no_probe_arg:…)`、
    #   **从没被真调过**,其中 `get_realtime_quote_extended`(作战台实时报价)/ `query_intraday_readings` /
    #   `query_redflags` 是夜链与作战台的主读口 —— 坏了不会有任何机器面报。
    "codes": ["000001"],
    "query": "平安银行",
    "sql": "SELECT 1 AS ok",
    "statement_type": "income",
    "industry_name": "银行",
}


def _probe_prev_trading_day() -> str:
    """上一交易日(不用今天:18:05 探针时当日部分源未必落齐 ⇒ 失败要能归因「工具坏了」)."""
    from src.calendar.trade_calendar import load_calendar_into_memory, prev_trading_day

    d = today_cn()
    try:
        return prev_trading_day(d).isoformat()
    except Exception:  # noqa: BLE001 · 手动入口进程里日历可能没加载
        load_calendar_into_memory([d.year, d.year - 1])
        return prev_trading_day(d).isoformat()


def _probe_scalar(sql: str) -> Any:
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(sql)
        row = cur.fetchone()
    if row is None:
        raise LookupError("探针取值 SQL 无行")
    return next(iter(row.values())) if isinstance(row, dict) else row[0]


def _probe_seat_ids() -> list[str]:
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("SELECT seat_id FROM actions GROUP BY seat_id ORDER BY count(*) DESC LIMIT 2")
        rows = cur.fetchall()
    ids = [str(r["seat_id"] if isinstance(r, dict) else r[0]) for r in rows]
    if len(ids) < 2:
        raise LookupError("actions 表不足 2 个席位")
    return ids


#: 参数名 → **现取**探针值(库里会变的 id / 日期 · 写死会随删行 / 换日失效 ⇒ 探针假红)。
#: 取值失败 ⇒ `skipped(no_probe_arg:<参数名>(现取失败 …))`,不冒充 ok、不报 broken(坏的是探针不是工具)。
PROBE_ARGS_DYNAMIC: dict[str, Callable[[], Any]] = {
    "trade_date": _probe_prev_trading_day,
    "decision_id": lambda: str(
        _probe_scalar(
            "SELECT decision_id FROM decisions WHERE voided_at IS NULL ORDER BY created_at DESC LIMIT 1"
        )
    ),
    "id": lambda: int(_probe_scalar("SELECT max(id) FROM intraday_analysis")),
    "trader_id": lambda: str(
        _probe_scalar(
            "SELECT trader_id FROM traders WHERE status = 'active' ORDER BY created_at LIMIT 1"
        )
    ),
    "seat_ids": _probe_seat_ids,
}

#: 🔴 **按 server 覆盖的探针参数** —— 同一个参数名在不同 server 里意思完全不同。
#: 首跑实测:`symbol='IF0'` 对期货是对的,对 `options_market` 直接「非法」;
#: `code='000001'` 对 A 股是对的,对 `hk_market` 不是港股码。
#: ⇒ **8/19 个 broken 是我自己参数写错的**,而它们和真坏的混在同一个红里。
#: 一个报一半假阳的检查器,两周内就会被读成「这格一直红,不用看」(#217 陷阱②的近亲)。
PROBE_ARGS_BY_SERVER: dict[str, dict[str, Any]] = {
    # 🔴 DEC-265 批 9(2026-10-03):server 键 = `CANONICAL_BUILDERS` 的 key;原 hk / macro / futures / us 四份合成
    #    `external_markets` 一份(四份参数名不撞:code·start·end / indicator / symbol·variety / ticker·a_code)。
    #    options_market 已退役(整 server);`code='00700'` 对港股工具对、对期货 / 美股工具不传(它们不收 code)。
    "external_markets": {
        "code": "00700",
        "start": "2026-08-01",
        "end": "2026-08-15",
        "indicator": "cpi",  # 小写 · 大写 'CPI' 被 macro 判非法
        # ⚠️ `get_position_rank_history` 的 symbol 在 schema 里是可选、在函数体里必填 ——
        #    schema 与实现不一致,探针照 schema 判会漏参数。这里按**实现**给值。
        "symbol": "IF0",
        "variety": "CU",
        "ticker": "AAPL",
        "a_code": "000001",
    },
    "query_intraday": {"indicator": "CPI_monthly"},  # 另一套枚举,与 macro 不同源
}

#: 🔴 **按 server.tool 覆盖**(第 6 批段四 · 2026-09-26):同一个 server 里同名参数意思也会不同 ——
#: `futures_market.variety`:DCE 榜要品种码(M)· CFTC 要中文商品名(黄金)· 库存 `CU` 才对。
#: 2026-09-25 探针 `get_cftc_cot`「variety 'CU' 不在 CFTC 源里」17 连败与 `query_china_macro`「'CPI_monthly' 不在库内」
#: 17 连败 = **探针参数漂,不是工具坏**(两条工具都在错误里印了合法值,照抄即可 · 先判漂再判坏)。
PROBE_ARGS_BY_TOOL: dict[str, dict[str, Any]] = {
    "external_markets.get_cftc_cot": {
        "variety": "黄金"
    },  # 商品表列前缀现取 · 2026-09-26 真调 12 个商品里有它
    "external_markets.get_dce_position_rank": {
        "variety": "M"
    },  # 豆粕 · tushare fut_holding DCE 榜品种码
    "query_intraday.query_china_macro": {
        "indicator": "CPI_yoy"
    },  # china_macro_monthly 现有键(iFinD EDB)
    # DEC-252(2026-09-27)· 研究读口:`stock_codes` 是 list 必填(通用表只有单码 `stock_code`)
    "query_intraday.query_stock_dimensions": {"stock_codes": ["000001"], "days_back": 2},
    # `#813`(2026-10-04)· 公告原文读口此前天天 `skipped(no_probe_arg:ann_date)` ⇒ 读口坏了没人知道。
    # 用一条**固定的历史公告**(结果稳定 ⇒ 失败只能归因「读口坏了」,不会是「今天没公告」)·
    # 2026-10-04 真调:pdf · 4 页 · 2,818 字。代价 = 每天 1 次 iFinD 公告下载(服务器读数按日窗口 · 日常用 0~26 次)
    # 2026-10-14:大单读口**只有当日**带主动买卖分类(历史日照实抛错 · `ifind_adapter.fetch_large_orders` docstring)
    #   ⇒ 用上一交易日探 = 结构性假红;探当日(18:05 当日快照已全)。值是可调用 ⇒ `build_probe_args` 现取。
    "china_market.get_large_orders": {"trade_date": lambda: today_cn().isoformat()},
    # DEC-309 标准基率工具:参数全可选,但不给条件工具照规则拒收(「全市场无条件基率没有意义」)⇒ 10-27 首探 broken「从没成功过」
    #   = 探针缺参不是工具坏(15:49 MCP 实调与 20:0x 只读实算都通)· 固定一个常见形态,结果稳定(10-27 实算独立 636 日)
    "query_intraday.query_form_base_rate": {"board": "10cm", "prev_boards": 2, "sealed": True},
    # 台账 #1164(2026-11-12)· 周会读数读口 `kind` 必填(六选一 · 不给默认值:读哪张表要写明)⇒ 探环境档检验(纯读 · 结果随库长)
    "ledger_read.query_weekly_readings": {"kind": "gear_check"},
    "china_market.get_announcement_body": {
        "code": "301071",
        "ann_date": "2026-09-08",
        "title_contains": "期限届满",
        "max_chars": 300,
    },
}

#: **已登记的 stub**(登记不做 ≠ 坏)· 出处写在值里,便于日后核这条登记还成不成立。
#: 🔴 判据来源是**已有的裁定**,不是我现场判断:DEC-152 体检把三个纯 stub 列为
#: 「红线1 防新依赖 ⇒ 登记不接」。把它们报成 broken 等于每天提醒一次「有个我们决定不做的事没做」。
#: ⚠️ 它们仍**不是 ok** —— 状态是 `skipped(declared_stub:...)`,分母里看得见。
DECLARED_STUBS: dict[str, str] = {
    # DEC-265 批 9(2026-10-03):四个 stub 连同所在 server 一起退役(`src/mcp_servers/_retired/` · stub 块已删)⇒ 现为空;
    # 以后再登记 stub 之前先问「为什么要留一个假工具给 LLM 看」(计划 §11.1 事实 2)。
}

#: 计费源(按周轮转 · 不是排除 —— 见模块头第三条)· DEC-265 起 level2 三件并入 china_market ⇒ 按**工具名**计费轮转
METERED_SERVERS: frozenset[str] = frozenset()
METERED_TOOLS: frozenset[str] = frozenset(
    {"get_order_book_5levels", "get_large_order_tick", "get_auction_cancel_rate"}
)

#: 轮转日:每周一 probe 计费源(其余日子标 skipped(metered_rotation) 且带 last_ok_at)
_METERED_WEEKDAY = 1

_PROBE_TIMEOUT_S = 20.0
#: 慢工具单独放宽(键 = `server.tool`)· 其余一律 `_PROBE_TIMEOUT_S`
_PROBE_TIMEOUT_BY_TOOL: dict[str, float] = {
    # DEC-309 标准基率工具扫两年日线:10cm · D−1 2 板 · 封板 实测 38 s(2026-10-27)· 20 s 必超时 = 假 broken
    "query_intraday.query_form_base_rate": 120.0,
}

#: 并发度 —— 🔴 **首跑实测顺序跑 >10min 超时**(187 个读工具,大半要走网络)。
#: 取 8 不取更大:上游有反爬与限频,把监控自己变成压测是本末倒置
#: (同 `intel_jobs` 对 akshare 的一贯克制)。8 × 20s 上限 ⇒ 最坏约 8 分钟,
#: 排在 18:05、18:10 issue_verify 之前跑得完。
_PROBE_CONCURRENCY = 8


def _is_write_tool(name: str, server: str | None = None) -> bool:
    if server == WRITE_SERVER and name not in _READ_ONLY_IN_WRITE_SERVER:
        return True
    return name.startswith(WRITE_PREFIXES)


def build_probe_args(
    input_schema: dict[str, Any], server: str = "", tool: str = ""
) -> tuple[dict[str, Any] | None, str]:
    """必填参数 → 探针入参;缺任何一个就返 (None, 缺的参数名).

    tool 覆盖 > server 覆盖 > 通用映射(见 `PROBE_ARGS_BY_TOOL` / `PROBE_ARGS_BY_SERVER`:同名参数意思会不同)。

    🔴 **缺参数必须报出参数名** —— 报一个笼统的「无法探测」等于告诉人「别管了」;
    报 `no_probe_arg:decision_id` 则是一条可执行的待办(去 PROBE_ARGS 加一行,或裁定它不该测)。
    """
    req = (input_schema or {}).get("required") or []
    props = (input_schema or {}).get("properties") or {}
    override = {
        **PROBE_ARGS_BY_SERVER.get(server, {}),
        **PROBE_ARGS_BY_TOOL.get(f"{server}.{tool}", {}),
    }
    args: dict[str, Any] = {}
    for k in req:
        if k in override:
            ov = override[k]
            try:
                args[k] = ov() if callable(ov) else ov
            except Exception as e:  # noqa: BLE001 · 同 PROBE_ARGS_DYNAMIC:取值失败 = 探针缺参
                return None, f"{k}(现取失败 {type(e).__name__}: {e!s:.60})"
        elif k in PROBE_ARGS:
            args[k] = PROBE_ARGS[k]
        elif k in PROBE_ARGS_DYNAMIC:
            try:
                args[k] = PROBE_ARGS_DYNAMIC[k]()
            except Exception as e:  # noqa: BLE001 · 取值失败 = 探针缺参,不是工具坏
                return None, f"{k}(现取失败 {type(e).__name__}: {e!s:.60})"
        else:
            return None, k
    # 🔴 **schema 可选 ≠ 实现可选**:`get_position_rank_history(symbol: str = "")` 的 schema 里
    #    symbol 不在 required,函数体第一行却 `raise symbol 必填` ⇒ 只按 required 组参会永远探失败,
    #    而失败原因看着像「工具坏了」。⇒ 该 server 若登记了某参数的规范值,**只要工具接受它就传**。
    #    只对**我显式登记过覆盖值的 server** 生效,不会给不认识的工具乱塞参数。
    for k, v in override.items():
        if k in props and k not in args:
            args[k] = v
    return args, ""


async def _list_all_tools() -> list[tuple[str, str, dict[str, Any]]]:
    """(server, tool, input_schema) 全量 —— 从**真 server 对象**枚举,不读文档.

    ⚠️ 刻意不读 `docs/generated/MCP_TOOLS.md`:那是机器生成的快照,
    而本检查要回答的正是「**现在**工具面上有什么」。读快照 = 拿昨天的名单查今天的健康。
    """
    # 🔴 DEC-265 批 9(2026-10-03):只枚举生产 5 进程(`CANONICAL_BUILDERS`)—— 各模块保留的 `build_*_server` 是回退用,
    #    再按 pkgutil 扫 `build_*` 会把同一工具数两遍(合并 server + 原模块)。
    from src.mcp_servers import CANONICAL_BUILDERS

    out: list[tuple[str, str, dict[str, Any]]] = []
    for key, mod_path, builder in CANONICAL_BUILDERS:
        try:
            server = _server_of(key)
            tools = await server.list_tools()
        except Exception as e:  # noqa: BLE001 · 单 server 隔离
            logger.warning(
                f"mcp_tool_probe · build {key}({mod_path}.{builder}) 失败 · {type(e).__name__}"
            )
            continue
        for t in tools:
            out.append((key, t.name, dict(t.inputSchema or {})))
    return out


@functools.cache
def _server_of(server_mod: str) -> Any:
    """每个 server 只 build 一次.

    ⚠️ 首版每探一个工具就 `builder()` 一次 —— 17 个 server 被重复构造 187 次,
    每次都要注册全部工具。**这不是主要耗时(网络才是),但它是纯浪费**,
    而且会让 17 份 `mcp_server_created` 日志刷满 187 遍,把真正的探测结果淹掉。
    """
    from src.mcp_servers import CANONICAL_BUILDERS

    for key, mod_path, builder in CANONICAL_BUILDERS:
        if key == server_mod:
            return getattr(importlib.import_module(mod_path), builder)()
    raise KeyError(f"mcp_tool_probe · {server_mod!r} 不在 CANONICAL_BUILDERS(DEC-265)")


async def _call_one(server_mod: str, tool: str, args: dict[str, Any]) -> tuple[int, str]:
    """真调一次 → (行数, 错误摘要)· 错误摘要为空 = ok."""
    server = _server_of(server_mod)
    # 🔴 `no_proxy_env()`(与 `mcp_data_probe` 同款理由 · DEC-129):scheduler 进程不保证
    #    带 NO_PROXY,国内源经代理会整片 `ProxyError`。首跑就吃了 3 个假 broken
    #    (`get_thsindex_popularity` / `get_small_cap_ranking` / `get_ah_premium`)——
    #    **报的是我们自己的网络环境,不是工具坏了**。
    timeout = _PROBE_TIMEOUT_BY_TOOL.get(f"{server_mod}.{tool}", _PROBE_TIMEOUT_S)
    try:
        with no_proxy_env():
            res = await asyncio.wait_for(server.call_tool(tool, args), timeout=timeout)
    except TimeoutError:
        return 0, f"timeout>{timeout:.0f}s"
    except Exception as e:  # noqa: BLE001 · 探针本身不许抛
        return 0, f"{type(e).__name__}: {e!s:.160}"
    # FastMCP 返 (content, raw) 或 content 列表;只数「有没有返东西」,不解读内容
    payload = res[0] if isinstance(res, tuple) else res
    return (len(payload) if hasattr(payload, "__len__") else 1), ""


async def probe_all(today: date_type | None = None) -> list[dict[str, Any]]:
    """全量读工具真调 → 逐条结果(纯探测 · 不写库)."""
    d = today or today_cn()
    metered_day = d.isoweekday() == _METERED_WEEKDAY
    rows: list[dict[str, Any]] = []
    todo: list[tuple[str, str, dict[str, Any]]] = []

    # 第一趟:纯本地分类(排除面 + 缺参面)—— 不碰网络
    for server_mod, tool, schema in await _list_all_tools():
        base = {"server": server_mod, "tool": tool}
        if _is_write_tool(tool, server_mod):
            # 按性质排除 —— 但照样入表,否则覆盖率分母会缩水成假象
            rows.append({**base, "status": "skipped", "skip_reason": "write_tool"})
            continue
        if (server_mod in METERED_SERVERS or tool in METERED_TOOLS) and not metered_day:
            rows.append({**base, "status": "skipped", "skip_reason": "metered_rotation(周一探)"})
            continue
        stub_reason = DECLARED_STUBS.get(f"{server_mod}.{tool}")
        if stub_reason:
            # 登记不做 ≠ 坏。⚠️ 但也**不是 ok** —— 三态里它是 skipped,分母里看得见。
            rows.append(
                {**base, "status": "skipped", "skip_reason": f"declared_stub:{stub_reason}"}
            )
            continue
        args, missing = build_probe_args(schema, server_mod, tool)
        if args is None:
            rows.append({**base, "status": "skipped", "skip_reason": f"no_probe_arg:{missing}"})
            continue
        todo.append((server_mod, tool, args))

    # 第二趟:有界并发真调
    sem = asyncio.Semaphore(_PROBE_CONCURRENCY)

    async def _one(server_mod: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        base = {"server": server_mod, "tool": tool}
        async with sem:
            t0 = now_cn()
            n, err = await _call_one(server_mod, tool, args)
            ms = int((now_cn() - t0).total_seconds() * 1000)
        if err and ("-4302" in err or "烧穿" in err):
            # 配额烧穿是额度事件(有专门的额度卡),不是工具坏了:记 skipped,不拉红、不算「新坏」
            return {
                **base,
                "status": "skipped",
                "skip_reason": f"quota_burned:{err[:120]}",
                "elapsed_ms": ms,
            }
        if err:
            return {**base, "status": "broken", "error": err, "elapsed_ms": ms}
        # 🔴 0 行**不算坏**:周末查当日龙虎榜本来就是 0 行。本检查只答「调得通吗」。
        return {**base, "status": "ok", "rows": n, "elapsed_ms": ms}

    logger.info(f"mcp_tool_probe · 待真调 {len(todo)} 个 · 并发 {_PROBE_CONCURRENCY}")
    rows.extend(await asyncio.gather(*(_one(s, t_, a) for s, t_, a in todo)))
    return rows


def persist(rows: list[dict[str, Any]]) -> int:
    """写台账 · `last_ok_at` 只在 ok 时前进(broken/skipped 保留上次成功时刻).

    🔴 这是「坏了多久无从考证」的解药:`last_ok_at` 不许被 broken 覆盖,
    否则每次探测都会把「上次好是什么时候」抹掉,而那正是唯一有用的那个数。
    """
    if not rows:
        return 0
    payload = [
        {
            "server": r["server"],
            "tool": r["tool"],
            "status": r["status"],
            "skip_reason": r.get("skip_reason"),
            "error": r.get("error"),
            "rows": r.get("rows"),
            "elapsed_ms": r.get("elapsed_ms"),
        }
        for r in rows
    ]
    with db_session() as conn, conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO mcp_tool_probe_log
              (server, tool, status, skip_reason, error, rows, elapsed_ms, last_ok_at, checked_at)
            VALUES
              (%(server)s, %(tool)s, %(status)s, %(skip_reason)s, %(error)s, %(rows)s,
               %(elapsed_ms)s, CASE WHEN %(status)s = 'ok' THEN now() ELSE NULL END, now())
            ON CONFLICT (server, tool) DO UPDATE SET
              status = EXCLUDED.status, skip_reason = EXCLUDED.skip_reason,
              error = EXCLUDED.error, rows = EXCLUDED.rows, elapsed_ms = EXCLUDED.elapsed_ms,
              checked_at = now(),
              last_ok_at = CASE WHEN EXCLUDED.status = 'ok' THEN now()
                                ELSE mcp_tool_probe_log.last_ok_at END,
              -- 🔴 连续坏轮数:只有 broken 才 +1,ok/skipped 一律归零。
              --    它答的是「坏了几轮」而不是「坏没坏」—— 单次快照分不开
              --    「抖了一下」和「真断了」,因为两者在一次探测里长得完全一样。
              consecutive_broken = CASE
                  WHEN EXCLUDED.status = 'broken'
                      THEN mcp_tool_probe_log.consecutive_broken + 1
                  ELSE 0 END
            """,
            payload,
        )
        conn.commit()
    return len(payload)


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """三态分开返 —— 🔴 **合成一个「N/M 正常」就等于把 skip 洗成 ok**(#217 陷阱②)."""
    ok = [r for r in rows if r["status"] == "ok"]
    broken = [r for r in rows if r["status"] == "broken"]
    skipped = [r for r in rows if r["status"] == "skipped"]
    by_reason: dict[str, int] = {}
    for r in skipped:
        key = str(r.get("skip_reason") or "?").split(":")[0]
        by_reason[key] = by_reason.get(key, 0) + 1
    return {
        "total": len(rows),
        "ok": len(ok),
        "broken": len(broken),
        "skipped": len(skipped),
        "skip_by_reason": dict(sorted(by_reason.items(), key=lambda kv: -kv[1])),
        "broken_list": [f"{r['server']}.{r['tool']}: {str(r.get('error'))[:70]}" for r in broken],
    }


def run_mcp_tool_probe() -> dict[str, Any]:
    rows = asyncio.run(probe_all())
    persist(rows)
    s = summarize(rows)
    if s["broken"]:
        logger.warning(
            f"mcp_tool_probe · **{s['broken']} 个工具真调失败** · {s['broken_list'][:5]}"
        )
    else:
        logger.info(f"mcp_tool_probe · {s['ok']} ok / 0 broken / {s['skipped']} skipped")
    return s


@scheduled_job(
    trigger="cron",
    operation="mcp_tool_probe",
    trading_day_only=False,
    hour=18,
    minute=5,
    day_of_week="mon-sun",
)
def job_mcp_tool_probe() -> dict[str, Any]:
    """18:05 全量读工具真调(含周末 —— 上游坏掉不挑交易日).

    刻意排在 `issue_verify`(18:10)与 18:20 运维日报之前,当天的读数当天就进卡。
    """
    return run_mcp_tool_probe()


__all__ = [
    "METERED_SERVERS",
    "METERED_TOOLS",
    "PROBE_ARGS",
    "PROBE_ARGS_BY_TOOL",
    "WRITE_PREFIXES",
    "build_probe_args",
    "job_mcp_tool_probe",
    "persist",
    "probe_all",
    "run_mcp_tool_probe",
    "summarize",
]
