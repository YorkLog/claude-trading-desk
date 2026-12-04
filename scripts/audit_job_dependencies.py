"""时序倒置**探查工具**(不是常驻自检 · 2026-08-16 · 阶段 2 线A · 机器⑤)

🔴🔴 **先读这一段:本脚本目前的假阳性率远超可用线,刻意没有注册成 job、没进
`SYSTEM_SELF_CHECKS` 的告警面。** 它是 ad-hoc 探查工具,不是检查器。

## 我在这上面测错了东西,记录下来省得下一个人再走一遍

三版演进与实测读数:

| 版本 | 归属粒度 | 输出对数 | 判定 |
|---|---|---|---|
| v1 | **文件级**读写 | **1,354** | 同模块几十个 job 共用一个文件 ⇒ 每个都被算成读方+写方 |
| v2 | **函数级传递闭包**(深度 4) | ~440 | 好很多,但仍不可用 |
| v3 | + 「读方 SQL 含当日约束」过滤 | **971**(反而多,因 v2 那次统计口径不同) | 仍不可用 |

🔴 **真正的问题不是粒度,是我测的根本不是那个缺陷**:

真实发生过的 4 次时序倒置 —— `ISSUE-43`(07:00 做T 的放行方是 06:15 哨兵)·
`ISSUE-45`(加急批 22:20 早于机会法庭收庭)· `DEC-176 §5-A`(T+N 回补闸挂错宿主)· `§5-B`
—— **全部是「同一条业务链上相邻两步」的先后错位**,不是泛化的表读写次序。

而表级「读方早于写方」在本系统**绝大多数是良性的**:`daily_quotes` 15:30 才写,
几十个 job 在那之前读它读的是昨天的,**那本来就是设计**。
⇒ 用表读写次序去找链上倒置,信噪比天然就低,再怎么调粒度都救不回来。

## 所以正确的做法是等一个东西,而不是硬做

它缺的是**「声明的依赖链」** —— 而那正是阶段 2 线B 第二项(**数据契约声明**)的产物:
`data_quality_tier.consumers` 已经在声明「谁消费这个字段」,把它扩到「谁依赖谁的产出」之后,
本脚本**换个输入源就是成品**(判据从「谁的 SQL 碰了同一张表」换成「谁声明了依赖谁」)。

铁律 41.2 三判据自查:① 真阻塞 = 依赖链声明不存在 ✅
② 真子集 = 换输入源即可,时刻解析/间隔分档/输出全部复用 ✅
③ 等待自产解药 = 线B 第二项**就在本阶段**,不是遥远的将来 ✅

---

以下为 v3 实现,保留供线B 落地后改造(**别直接拿它的输出当结论**)。

原始设计说明:**读方跑在写方前面** 的机械检出

## 为什么做成可重复的脚本,而不是一次性分析

「时序/宿主对不上,而失败形态是静默的」在本系统**已经第 4 次**
(`ISSUE-43` 07:00 做T 的放行方在 06:15 早它 45 分钟 · `ISSUE-45` 加急批 22:20 起跑早于机会法庭收庭 ·
`DEC-176 §5-A` T+N 回补闸挂错宿主 · `§5-B` 每周一必然没有授权令)。

DEC-180 已把「起跑 = **最后一个必需输入落库 + 边际**」写进 `MAP-DECISION` §2,
**但只应用到 EOD 重任务,没回头审存量**(DESIGN-C 机器⑤ 原文)。
⇒ 一次性全审做完就会过期;做成脚本才能每次改排班时复跑。

## 判据(**候选,不是结论** —— 这一点别弱化)

对每张表:找出「写它的 job」与「读它的 job」,若**读方的当日时刻早于写方**,
则该读方当天读到的是**昨天的数据**。

🔴 **这本身不一定是缺陷** —— 大量消费本来就是跨日的(EOD 数据次晨消费是正常设计)。
所以输出按「**间隔多短**」排序:

- **间隔 < 60 分钟** = 高度可疑(像是排班时没算对,而不是有意跨日)
- 间隔 1~4 小时 = 值得看一眼
- 间隔 > 4 小时 = 大概率是有意的跨日消费

⚠️ **本脚本不判对错,只把「谁在谁前面」摆出来。** 判断需要人/上下文 ——
这正是 `ISSUE-43` 三选一(授权 arm 权 / 落库即 armed / 挪时刻)那种取舍。

## 已知边界(照抄 `gen_system_map` 的四个失败模式,不重复发明)

1. 动态表名(表名作函数参数传)扫不到 —— `pending_work#97` 登记在案
2. 一个模块里多个 job 共用文件 ⇒ 文件级读写会**把同模块所有 job 都算成读方/写方**
   (**故意从宽**:漏报比误报危险)
3. 只覆盖**本地 0-LLM job**;Cowork LLM 任务的 cron 在 Layer2 JSON 里,本脚本不读
   (那 11 个任务的时序由 `MAP-DECISION` §2 人工维护)
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# ⚠️ Windows 控制台默认 GBK ⇒ 输出里的 emoji 会抛 UnicodeEncodeError(同 verify_data_contracts)。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

#: 间隔阈(分钟)· 判断常量 · 依据见模块 docstring 的三档解释
SUSPICIOUS_MIN = 60
WORTH_LOOK_MIN = 240


def _minutes(hour: str, minute: str) -> list[int]:
    """cron 的 hour/minute 串 → 当日分钟数列表 · 解析不了返空(如 `*/5`、`0-23`)."""

    def _vals(s: str, hi: int) -> list[int]:
        s = str(s).strip()
        if not s or any(c in s for c in "*/-"):
            return []
        out: list[int] = []
        for part in s.split(","):
            part = part.strip()
            if part.isdigit() and 0 <= int(part) <= hi:
                out.append(int(part))
        return out

    hs, ms = _vals(hour, 23), _vals(minute, 59)
    if not hs or not ms:
        return []
    return sorted({h * 60 + m for h in hs for m in ms})


#: 传递闭包深度 · 判断常量
#: 🔴 第一版按**文件级**读写归属,读出 **1,354 对** —— 假阳性接近 100%
#:    (同一模块里几十个 job 共用一个文件 ⇒ 每个 job 都被算成每张表的读方与写方)。
#:    DESIGN-C 阶段 0 判据明写「**假阳性率 < 20%**」,那种输出比没有更糟:
#:    它会被忽略,而被忽略的检出正是机器⑥「检出了但没人看见」。
#: ⇒ 改**函数级传递闭包**:从 job 函数出发,沿调用名展开 N 层,只归属真正够得到的 SQL。
CLOSURE_DEPTH = 4


def _reachable_sql(entry: str, idx: dict[str, str], depth: int = CLOSURE_DEPTH) -> str:
    """从 job 函数出发,沿调用图展开 `depth` 层,拼出它**够得到的**全部源码文本.

    ⚠️ `build_func_index` 只收**全仓唯一名**的函数(同名多处会被丢弃)——
    那是它自己的取舍,本脚本沿用,不重新发明。后果:重名工具函数里的 SQL 归属不到,
    **属漏报**。漏报比误报安全(误报会让整张表没人看)。
    """
    seen: set[str] = set()
    frontier = {entry}
    blobs: list[str] = []
    for _ in range(depth):
        nxt: set[str] = set()
        for name in frontier:
            if name in seen or name not in idx:
                continue
            seen.add(name)
            src = idx[name]
            blobs.append(src)
            nxt |= called_names_cached(src)
        frontier = nxt - seen
        if not frontier:
            break
    return "\n".join(blobs)


_TODAY_MARKERS = (
    "CURRENT_DATE",
    "today_cn",
    "= %(d)s",
    "trade_date = %s",
    "::date = ",
    "now()::date",
)


def _needs_today(blob: str) -> bool:
    return any(m in blob for m in _TODAY_MARKERS)


_CALLED_CACHE: dict[int, set[str]] = {}


def called_names_cached(src: str) -> set[str]:
    from scripts.gen_system_map import called_names

    k = hash(src)
    if k not in _CALLED_CACHE:
        _CALLED_CACHE[k] = called_names(src)
    return _CALLED_CACHE[k]


def build() -> dict[str, Any]:
    from scripts.gen_system_map import (
        _import_job_modules,
        build_func_index,
        collect_tables,
        scan_sql,
    )

    _import_job_modules()
    from src.scheduler.registry import collect_registered

    # `collect_tables()` 返 {"name", "kind", "ncols", …}· 只取真表(view/matview 无独立写方)
    tables = [t["name"] for t in collect_tables() if t.get("kind") == "table"]
    idx = build_func_index()

    # job → 时刻 + **它自己够得到的**读写集合(函数级传递闭包)
    sched: dict[str, dict[str, Any]] = {}
    n_jobs = 0
    for j in collect_registered():
        n_jobs += 1
        kw = {k: str(v) for k, v in j.trigger_kwargs.items()}
        mins = _minutes(kw.get("hour", ""), kw.get("minute", ""))
        if not mins or j.trigger != "cron":
            continue
        blob = _reachable_sql(j.func.__name__, idx)
        r, w = scan_sql(blob, tables) if blob else (set(), set())
        sched[j.operation] = {
            "at": mins[0],
            "dow": kw.get("day_of_week", "daily"),
            "read": r,
            "write": w,
            "same_day": _needs_today(blob),
            "trading_only": j.trading_day_only,
        }

    findings: list[dict[str, Any]] = []
    for table in tables:
        writers = [(op, s) for op, s in sched.items() if table in s["write"]]
        readers = [(op, s) for op, s in sched.items() if table in s["read"]]
        for wop, ws in writers:
            for rop, rs in readers:
                if wop == rop or rs["at"] >= ws["at"]:
                    continue
                # 读方 SQL 里没有任何「当日」约束 ⇒ 它消费的是历史面,跨日是正常设计,不报
                if not rs["same_day"]:
                    continue
                # 星期集合无交集 ⇒ 本来就不同天跑,不构成倒置
                if "daily" not in (ws["dow"], rs["dow"]) and ws["dow"] != rs["dow"]:
                    continue
                gap = ws["at"] - rs["at"]
                findings.append(
                    {
                        "table": table,
                        "writer": wop,
                        "writer_at": f"{ws['at'] // 60:02d}:{ws['at'] % 60:02d}",
                        "reader": rop,
                        "reader_at": f"{rs['at'] // 60:02d}:{rs['at'] % 60:02d}",
                        "gap_min": gap,
                        "tier": (
                            "🔴高度可疑"
                            if gap < SUSPICIOUS_MIN
                            else ("🟡值得看" if gap < WORTH_LOOK_MIN else "⚪大概率有意跨日")
                        ),
                    }
                )
    findings.sort(key=lambda f: (f["gap_min"], f["table"]))
    return {"jobs": n_jobs, "scheduled": len(sched), "tables": len(tables), "findings": findings}


def main() -> None:
    res = build()
    hi = [f for f in res["findings"] if f["gap_min"] < SUSPICIOUS_MIN]
    mid = [f for f in res["findings"] if SUSPICIOUS_MIN <= f["gap_min"] < WORTH_LOOK_MIN]
    print(
        f"job {res['jobs']} · 可解析定时 {res['scheduled']} · 表 {res['tables']} "
        f"⇒ 读早于写 {len(res['findings'])} 对 "
        f"(🔴<{SUSPICIOUS_MIN}min {len(hi)} · 🟡<{WORTH_LOOK_MIN}min {len(mid)} · "
        f"⚪其余 {len(res['findings']) - len(hi) - len(mid)})\n"
    )
    print("🔴 高度可疑(间隔 <60min · 像排班没算对,不像有意跨日):")
    for f in hi:
        print(
            f"  {f['table']:<32} 读 {f['reader']}@{f['reader_at']} "
            f"→ 写 {f['writer']}@{f['writer_at']}  (早 {f['gap_min']}min)"
        )
    if not hi:
        print("  (无)")
    print("\n🟡 值得看一眼(60~240min):")
    for f in mid[:25]:
        print(
            f"  {f['table']:<32} 读 {f['reader']}@{f['reader_at']} "
            f"→ 写 {f['writer']}@{f['writer_at']}  (早 {f['gap_min']}min)"
        )
    if len(mid) > 25:
        print(f"  … 另 {len(mid) - 25} 对(no silent caps:总数见上行)")


if __name__ == "__main__":
    main()
