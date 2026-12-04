"""MCP 读口返回结构 · 机器采样生成件(2026-10-04 建 · `pending_work #811`)

为什么存在
----------
全链演练(2026-10-03)子代理四次白耗轮次:猜错 server 前缀(F15)· 写 python 解析工具返回时猜错字段名
(F16 · `KeyError 'id' / 'concept_code'`)· 默认参调用返回过大被截断 / 落成文件再整读被拒(F04 / F09)。
现查(2026-10-04):193 个工具里绝大多数 description **已经手写了返回字段** —— 缺的不是「有没有写」,
而是 ① 手写的字段表改代码就漂、没有任何东西核它 ② **默认参一调返回多大**从没人量过
(实测 `query_active_directions()` 默认 25 万字、`query_futures_basis()` 近 20 万字)。
⇒ 本脚本**按真实调用采样**:字段名是实际返回的键(不是 description 里写的),体量是默认参实调的字符数。

范围
----
- 只采 PG 读口两个 server:`query_intraday` / `ledger_read`。
  `china_market` / `external_markets` 多为外部 API 实时取数(iFinD 有周配额)⇒ 不采样,字段看各自 description;
  `record_decision` 是写口 ⇒ 不采样。
- 🔴 **只读护栏**:进程启动即设 `PGOPTIONS=-c default_transaction_read_only=on` ⇒ 本进程的每个 PG 会话都是只读事务,
  任何读口若偷偷写库会当场报 `ReadOnlySqlTransaction`,印进生成件「⛔ 读口写库」并让本脚本 exit 1(夜核报红)。
  比「静态分析说它不写」硬 —— `MCP_TOOLS.md` 的写表列是模块级粗粒度(见 `gen_system_map.py` 头注坑 2)。
- 🔴 **遥测静音**:采样调用会触发常量探针(`CONSTPROBE` 日志行),而 `constants_job` 17:50 解析 `logs/*.log`
  算触顶率 / 命中率 ⇒ 采样流量会污染生产遥测。本进程把 `src.core.const_probe._emit` 换成空函数。
  (2026-10-04 首次手工采样时没静音,往 `logs/db-20261004.log` 写进 10 行探针 —— 量级可忽略,但夜跑会天天写。)

跑法
----
    uv run python scripts/gen_mcp_returns.py

输出 `docs/generated/MCP_RETURNS.md`。夜跑 = `system_map_nightly`(18:05)在 `gen_system_map.py` 之后跑本脚本。
exit 0 = 正常 · 1 = 有读口在只读护栏下报写库(要看)· 2 = 自身故障。

空结果的处理:默认参当天无数据(周末 / 长假 / 盘中表)⇒ 沿用上一次生成件里该工具的字段格,并标采样日;
上一次也没有 ⇒ 印「无样本」。字段格永远是**实际出现过**的键,不是猜的。
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import importlib
import json
import os
import pathlib
import re
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT_PATH = ROOT / "docs" / "generated" / "MCP_RETURNS.md"

#: 采样的 server(PG 读口)· 键与 `src.mcp_servers.CANONICAL_BUILDERS` 第一列同名
SAMPLED_SERVERS = ("query_intraday", "ledger_read")

#: 必填参的样本值(只读调用 · 选一只长期有数据的票)· 不在表里的必填参 ⇒ 不采样,印「需必填参」
SAMPLE_ARGS: dict[str, Any] = {
    "code": "600519",
    "stock_code": "600519",
    "codes": ["600519"],
    "stock_codes": ["600519"],
    "ts_code": "600519.SH",
    "sector_name": "半导体",
    "query": "某股",
}

#: 按工具覆盖的样本参(运行时从库里取 · 只读)—— 固定样本票拿不到数据、而该工具又常用的才放这里
RUNTIME_ARGS: dict[str, dict[str, Any]] = {}


def _fill_runtime_args() -> None:
    """`get_holding` 拿固定样本票恒为 None(不在持仓里)⇒ 取一只在持仓的票当样本;取不到就不覆盖。"""
    from src.db.pool import db_session

    with db_session() as conn:
        row = conn.execute(
            "SELECT code FROM holdings WHERE closed_at IS NULL ORDER BY code LIMIT 1"
        ).fetchone()
    if row:
        RUNTIME_ARGS["get_holding"] = {"code": row["code"] if isinstance(row, dict) else row[0]}


#: 体量档(按默认参实调返回的 JSON 字符数)· 档而不是精确数 ⇒ 夜跑 diff 只在跨档时出现
SIZE_BUCKETS: tuple[tuple[int, str], ...] = (
    (10_000, "≤1万"),
    (40_000, "1万~4万"),
    (100_000, "⚠️ 4万~10万"),
)
SIZE_TOP = "⛔ >10万"

READONLY_MARK = "ReadOnlySqlTransaction"


def callable_prefix(server_key: str) -> str:
    """server 键 → 会话里真实的工具调用名前缀(`CANONICAL_LAUNCHERS` 的 config 键 = china-invest-<键连字符>)。"""
    return f"mcp__china-invest-{server_key.replace('_', '-')}__"


def size_bucket(chars: int) -> str:
    for upper, label in SIZE_BUCKETS:
        if chars <= upper:
            return label
    return SIZE_TOP


def _ordered_union(rows: list[dict[str, Any]]) -> list[str]:
    seen: dict[str, None] = {}
    for r in rows:
        for k in r:
            seen.setdefault(str(k), None)
    return list(seen)


def shape_of(obj: Any) -> tuple[str, str]:
    """返回 (形状, 字段格)。list[dict] 取全部行的键并集(首行缺键的可选列也收);dict 再展开一层 list[dict] / dict。"""
    if obj is None:
        return "None", ""
    if isinstance(obj, list):
        dict_rows = [r for r in obj if isinstance(r, dict)]
        if not obj:
            return "list", ""
        if not dict_rows:
            return f"list[{type(obj[0]).__name__}]", ""
        return "list[dict]", " · ".join(_ordered_union(dict_rows))
    if isinstance(obj, dict):
        parts: list[str] = []
        for k, v in obj.items():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                parts.append(f"{k}[]→{{{' · '.join(_ordered_union(v))}}}")
            elif isinstance(v, dict) and v and len(v) <= 40:
                parts.append(f"{k}{{{' · '.join(str(x) for x in v)}}}")
            else:
                parts.append(str(k))
        return "dict", " · ".join(parts)
    return type(obj).__name__, ""


_ROW_RE = re.compile(r"^\| `(?P<tool>[a-z0-9_]+)` \|(?:[^|]*\|){3} (?P<fields>.*?) \|$")


def parse_previous(md_text: str) -> dict[str, str]:
    """从上一版生成件取每个工具的字段格(给「今天默认参无数据」沿用)。"""
    prev: dict[str, str] = {}
    for line in md_text.splitlines():
        m = _ROW_RE.match(line)
        if m:
            prev[m.group("tool")] = m.group("fields")
    return prev


def carry_over(fields_cell: str, sampled_on: str) -> str:
    """把上一版的字段格标成「沿用」;已是沿用格的保留原采样日(不层层套)。"""
    if not fields_cell or fields_cell.startswith("无样本"):
        return "无样本(默认参无数据 · 且此前从未采到)"
    if fields_cell.startswith("(沿用"):
        return fields_cell
    return f"(沿用 {sampled_on} 前的采样){fields_cell}"


def _decode_result(res: Any) -> tuple[Any, int]:
    """FastMCP `call_tool` 返回 (content, structured) 或 content 列表 → (Python 对象, JSON 字符数)。"""
    structured = None
    content = res
    if isinstance(res, tuple):
        content, structured = res
    text = "".join(getattr(c, "text", "") for c in content or [])
    if isinstance(structured, dict) and "result" in structured:
        obj = structured["result"]
    else:
        try:
            obj = json.loads(text) if text else None
        except ValueError:
            obj = text
    chars = len(text) if text else len(json.dumps(obj, ensure_ascii=False, default=str))
    return obj, chars


def _mute_probes() -> None:
    import src.core.const_probe as cp

    cp._emit = lambda payload: None  # type: ignore[assignment]  # noqa: ARG005


async def _sample_server(server_key: str, mod: str, fn: str) -> list[dict[str, Any]]:
    srv = getattr(importlib.import_module(mod), fn)()
    rows: list[dict[str, Any]] = []
    for t in sorted(await srv.list_tools(), key=lambda x: x.name):
        schema = t.inputSchema or {}
        required = list(schema.get("required", []))
        missing = [r for r in required if r not in SAMPLE_ARGS]
        rec: dict[str, Any] = {"tool": t.name, "required": required}
        if missing:
            rec["status"] = f"未采样(需必填参 {', '.join(missing)})"
            rows.append(rec)
            continue
        args = {r: SAMPLE_ARGS[r] for r in required}
        args.update(RUNTIME_ARGS.get(t.name, {}))
        try:
            obj, chars = _decode_result(await srv.call_tool(t.name, args))
        except Exception as exc:  # noqa: BLE001 - 单工具失败只记一格,不拖垮整份生成件
            msg = f"{type(exc).__name__}: {exc}"
            rec["status"] = (
                "⛔ 读口写库(只读护栏拦下)" if READONLY_MARK in msg else f"调用失败 · {msg[:120]}"
            )
            rec["readonly_violation"] = READONLY_MARK in msg
            rows.append(rec)
            continue
        kind, fields = shape_of(obj)
        rec.update(kind=kind, fields=fields, size=size_bucket(chars), args=args)
        rows.append(rec)
    return rows


def _cell(text: str) -> str:
    """表格格内不许出现竖线与换行(异常信息里可能有)· 否则整行错列、下一夜 `parse_previous` 也读歪。"""
    return text.replace("|", "/").replace("\n", " ")


def render(sampled: dict[str, list[dict[str, Any]]], prev: dict[str, str], now: str) -> str:
    today = now[:10]
    lines = [
        "# MCP 读口 · 返回字段与默认调用体量(机器采样)\n",
        "> 🤖 **机器生成 · 请勿手改** —— 生成命令 `uv run python scripts/gen_mcp_returns.py`"
        f" · 生成时刻 {now} · 夜跑 = `system_map_nightly` 18:05",
        "> 字段 = **默认参(必填参用样本值)实调一次**拿到的真实键(list[dict] 取全部行并集),不是 description 里手写的;"
        "体量 = 返回 JSON 字符数分档。只读护栏(`default_transaction_read_only`)下采样,遥测探针静音。",
        "> **怎么用**:写代码解析某个工具的返回前,按本表的字段名写,别猜;体量 ⚠️ / ⛔ 的工具**先带 limit / 过滤参**"
        "(参数看工具 description),否则返回会被截断或落成文件。调用名 = 小节标题里的前缀 + 工具名"
        "(加载工具用 ToolSearch 搜**裸工具名**,别自拼前缀)。",
        "> 未采样的 server:`china_market` / `external_markets`(外部 API · iFinD 周配额)· `record_decision`(写口)"
        "—— 它们的返回字段看各自 description;server ↔ 工具清单见 `MCP_TOOLS.md`。",
        "",
    ]
    for server_key in SAMPLED_SERVERS:
        rows = sampled.get(server_key, [])
        lines += [
            f"## `{server_key}`({len(rows)} 工具)· 调用名前缀 `{callable_prefix(server_key)}`",
            "",
            "| 工具 | 必填参 | 默认调用 | 体量 | 字段 |",
            "|---|---|---|---|---|",
        ]
        for r in rows:
            req = ", ".join(r["required"]) or "—"
            if "status" in r:
                lines.append(
                    f"| `{r['tool']}` | {req} | {_cell(r['status'])} | — | {prev.get(r['tool'], '—')} |"
                )
                continue
            fields = r["fields"]
            if not fields:
                fields = carry_over(prev.get(r["tool"], ""), today)
            lines.append(f"| `{r['tool']}` | {req} | {r['kind']} | {r['size']} | {_cell(fields)} |")
        lines.append("")
    return "\n".join(lines) + "\n"


async def _main_async() -> dict[str, list[dict[str, Any]]]:
    from src.mcp_servers import CANONICAL_BUILDERS

    out: dict[str, list[dict[str, Any]]] = {}
    _fill_runtime_args()
    for key, mod, fn in CANONICAL_BUILDERS:
        if key in SAMPLED_SERVERS:
            out[key] = await _sample_server(key, mod, fn)
    return out


#: libpq 在建连时读这个环境变量 ⇒ 本进程每个 PG 会话默认只读事务
READONLY_PGOPTIONS = "-c default_transaction_read_only=on"


def main() -> int:
    # 🔴 只读护栏必须在任何 psycopg 连接建立之前设好;放在 main() 而不是模块顶层 ——
    #    测试会 import 本模块测纯函数,模块级设置会把同一 pytest 进程里后续的写库测试全变成只读而红
    os.environ["PGOPTIONS"] = READONLY_PGOPTIONS
    _mute_probes()
    try:
        sampled = asyncio.run(_main_async())
    except Exception as exc:  # noqa: BLE001
        print(f"gen_mcp_returns 自身故障: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    prev = parse_previous(OUT_PATH.read_text(encoding="utf-8")) if OUT_PATH.exists() else {}
    now = _dt.datetime.now(_dt.UTC).astimezone(_dt.timezone(_dt.timedelta(hours=8)))
    OUT_PATH.write_text(render(sampled, prev, now.strftime("%Y-%m-%d %H:%M")), encoding="utf-8")
    violations = [
        f"{k}.{r['tool']}"
        for k, rows in sampled.items()
        for r in rows
        if r.get("readonly_violation")
    ]
    n = sum(len(v) for v in sampled.values())
    print(f"MCP_RETURNS.md 已写 · {n} 工具 · 读口写库 {len(violations)}")
    if violations:
        print("⛔ 读口写库(只读护栏拦下):" + ", ".join(violations))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
