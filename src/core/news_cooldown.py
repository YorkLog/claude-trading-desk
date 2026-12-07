"""快讯源冷却的**跨进程共享面**(W1-5 · 2026-09-11 · AUDIT-2026-09-11 N10 / N20 / `#559`)

## 两个病,一个载体

- **N10 · 断网被当源挂**:`fetch_cls_telegraph_5min` 对每个 `FuturesTimeout` 写 1h 冷却;09-11 14:0x
  本机断网 15 分钟,四源同刻 8 秒超时 ⇒ 各罚 1 小时 ⇒ 13:55→15:10 断供 70 分钟(尾盘窗前无新闻)。
  同一 tick 内 ≥ `NETWORK_FAULT_MIN_SOURCES` 个源同时超时 = 本机网络故障,不是四家同时挂 ⇒ 只冷却
  `NETWORK_FAULT_COOLDOWN_S`。
- **N20 · MCP 不共享冷却**:`get_cls_telegraph`(另一个进程)每调先烧 8 秒等 cls hang,再标
  `cls:DataSourceTimeoutError`;夜链每席都等一次。进程内字典分享不了 ⇒ 落一个小 JSON 文件,
  job 写、MCP 读;读不到 / 坏了一律当「无冷却」(fail-open · 宁多拉一次)。

本模块只有纯函数与文件读写,零 akshare、零 PG、零 mcp_servers import(fetch 层与 MCP 层都能 import)。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

#: 单源超时的常规冷却(A4 负缓存 · 防超时线程堆积:每次 hang 留一个僵尸线程)
#: 2026-10-14 3600 → 600(用户当场拍板):10-14 10:30 东财 / 10:55 新浪各超时一次 ⇒ 各冷却 1h,
#:   盘中 4 个直播源断 2 个约 1h(停到 11:32 调度器重启才恢复);东财恢复时一次补进 67 条撞上加急扫描每源配额。
#:   10 分钟一次足够防线程堆积;同刻 ≥3 源超时的「本机断网」档(300s)不变。
SOURCE_TIMEOUT_COOLDOWN_S: float = 600.0
#: 同一 tick 内 ≥ 这么多源同时超时 ⇒ 判本机网络故障
NETWORK_FAULT_MIN_SOURCES: int = 3
#: 网络故障判定下的冷却(断网通常几分钟 · 1h 会把尾盘窗前的新闻整段吞掉)
NETWORK_FAULT_COOLDOWN_S: float = 300.0
#: cls 源(09-02 起 0 行入库 · 每次 8 秒 hang)· 移到链尾并把超时降到 3 秒
CLS_TIMEOUT_S: float = 3.0
DEFAULT_TIMEOUT_S: float = 8.0

#: 🔴 **判死并下线的源**(`#871` · 2026-10-12)· 源名 → 判死依据(写进 job 回执 · 人读得到为什么不拉)。
#:
#: 「每轮报超时 + 冷却 1h」是给**会自己恢复**的源设计的;对一个已经死透的源,它变成每小时一条 `超时 3s(hang)·
#: 冷却 3600s` + 每天一条 `[cls_source_dead]` + MCP 诊断行常驻 `cls:cooldown`,周会每周把它当「复发」重新登记
#: (`#559` 09-11 → `#833` 10-07 → `#871` 10-11 · 同一个死源三次进台账)。判死就要**明确下线**,不再每轮试。
#:
#: 复活 = 从这里删掉那一行(job 链里的条目原样保留 · 一行开关),改完 `pm2 restart china-invest-scheduler`。
RETIRED_SOURCES: dict[str, str] = {
    "cls": (
        "2026-10-12 判死(#871):akshare stock_info_global_cls 所依赖的 www.cls.cn/nodeapi/telegraphList "
        "实测 HTTP 404(站点改版 · akshare 内部 10 次重试即所谓「hang」· 45s 超时仍不返 ⇒ 不是超时参数问题);"
        "库内 source='cls' 历史 0 行;用户 2026-10-07 拍板不换源(#833 · 现有 ths / em / futu / sina + 彭博 / 路透已够)"
    ),
}
#: 下线源写进共享冷却文件的时长(MCP `get_cls_telegraph` 读同一份文件 ⇒ 不再每调先等它 3 秒)· 每 tick 续期
RETIRED_COOLDOWN_S: float = 7 * 86400.0


def retired_reason(source: str) -> str | None:
    """源已判死下线 ⇒ 判死依据;否则 None."""
    return RETIRED_SOURCES.get(source)


_ROOT = Path(__file__).resolve().parents[2]
COOLDOWN_FILE: Path = _ROOT / "var" / "news_source_cooldown.json"


def cooldown_seconds(n_timed_out: int) -> float:
    """本 tick 超时源数 → 应写的冷却秒数(纯函数)."""
    if n_timed_out >= NETWORK_FAULT_MIN_SOURCES:
        return NETWORK_FAULT_COOLDOWN_S
    return SOURCE_TIMEOUT_COOLDOWN_S


def write_cooldown_file(until_by_source: dict[str, float], path: Path = COOLDOWN_FILE) -> bool:
    """把 {source: 冷却截止 epoch} 原子写到共享文件 · 失败返 False 不抛(写不成只影响 MCP 少省 8 秒)."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps({k: float(v) for k, v in until_by_source.items()}, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def read_cooldown_file(path: Path = COOLDOWN_FILE, *, now: float | None = None) -> dict[str, float]:
    """读共享冷却 · 只返**仍在冷却中**的源 · 读不到 / 坏了 ⇒ {}(fail-open)."""
    now = time.time() if now is None else now
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for k, v in raw.items():
        try:
            until = float(v)
        except (TypeError, ValueError):
            continue
        if until > now:
            out[str(k)] = until
    return out


__all__ = [
    "CLS_TIMEOUT_S",
    "COOLDOWN_FILE",
    "DEFAULT_TIMEOUT_S",
    "NETWORK_FAULT_COOLDOWN_S",
    "NETWORK_FAULT_MIN_SOURCES",
    "RETIRED_COOLDOWN_S",
    "RETIRED_SOURCES",
    "SOURCE_TIMEOUT_COOLDOWN_S",
    "cooldown_seconds",
    "read_cooldown_file",
    "retired_reason",
    "write_cooldown_file",
]
