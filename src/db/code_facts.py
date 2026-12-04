"""代码事实扫描(0175 · 让 `rule` / `promise` 类 wire 有探针可写 · 消 `pending_work#261` 第二段)

## 自描述扫描:扫什么由 `wiring_registry` 自己说

扫描器**不另立配置文件** —— 它读 `wiring_registry.producer_ref / consumer_ref`,
把形如下面三种前缀的值当作待核事实,其余忽略:

| 形态 | 问什么 | 判 present 的方式 |
|---|---|---|
| `symbol:<相对路径>::<符号名>` | 代码里有没有这个函数 / 常量 / 类 | 文件存在 ∧ 出现 `def <名>` / `class <名>` / `<名> =` / `<名>:` |
| `text:<相对路径>::<子串>` | 文件里有没有这句话(spec 规则的存在性) | 子串命中 |
| `file:<相对路径>` | 文件在不在 | `Path.exists()` |

🔴 **不给扫描器单独的清单** —— 那会立刻变成第二个要对账的地方(机器⑥:
「手里拿着问题而不是载体时,猜错就重造一个更差的版本」)。
闭环是:**wire 说要核什么 → 本模块核 → 探针查结果**。

## 🔴 `symbol:` 的判据刻意写宽,理由写在这里

判 `def X` / `class X` / `X =` / `X:` 四种形态,而不是 AST 解析。
理由:本表要回答的是「**这个东西还在不在**」,不是「它的类型是什么」。
用 AST 会把 `X: int` 这种纯注解声明判成不存在,而那恰恰是「插座建了没人填」
(`same_chain_pct` 那一族)的典型写法 —— **判据写窄比没有判据更坏**。
误判方向也刻意选在安全侧:宁可把「注释里提到 X」判成存在(偏绿),
也不要把「X 以另一种合法写法存在」判成消失(假红会训练出忽略告警的习惯)。
⚠️ 因此 `symbol:` **不适合当唯一判据**去证明「某个闸真的在执行」——
它只证明**载体还在**。「闸真的拦住了东西」要靠该闸自己的落库读数(`table`/`field` 类 wire)。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from src.core.logging import get_logger

logger = get_logger("db")

ROOT = Path(__file__).resolve().parents[2]

#: 被当作待核事实的三个前缀(其余 producer_ref/consumer_ref 值一律忽略)
FACT_PREFIXES: tuple[str, ...] = ("symbol:", "text:", "file:")


def parse_fact_key(raw: str) -> tuple[str, str, str | None] | None:
    """`symbol:path::name` → ('symbol', path, name);不合形态返 None."""
    for pfx in FACT_PREFIXES:
        if not raw.startswith(pfx):
            continue
        kind = pfx.rstrip(":")
        body = raw[len(pfx) :]
        if kind == "file":
            return (kind, body.strip(), None)
        if "::" not in body:
            return None
        path, needle = body.split("::", 1)
        return (kind, path.strip(), needle)
    return None


def check_fact(kind: str, path: str, needle: str | None) -> tuple[bool, dict[str, Any]]:
    """核一条事实 · 返 (present, detail)."""
    f = ROOT / path
    if not f.exists():
        return (False, {"why": "file_missing", "path": path})
    if kind == "file":
        return (True, {"path": path})
    try:
        src = f.read_text(encoding="utf-8")
    except OSError as e:  # noqa: PERF203 · 读不了就是核不了,如实报
        return (False, {"why": f"unreadable:{type(e).__name__}", "path": path})
    if kind == "text":
        hit = (needle or "") in src
        return (hit, {"path": path, "needle": (needle or "")[:80], "hit": hit})
    # symbol:四种合法声明形态(判据刻意写宽 · 理由见模块 docstring)
    name = re.escape(needle or "")
    pat = re.compile(rf"^\s*(?:def\s+{name}\b|class\s+{name}\b|{name}\s*[:=])", re.MULTILINE)
    hit = bool(pat.search(src))
    return (hit, {"path": path, "symbol": needle, "hit": hit})


def collect_fact_keys(conn: psycopg.Connection[Any]) -> list[str]:
    """从 `wiring_registry` 的两个 ref 列收集全部待核事实键(自描述 · 无独立清单).

    🔴 只收 **非 `retired`** 的接线(2026-09-21):`retired` 行说的正是「这条线的载体已经退役」——
    再去核它引用的 symbol / file 在不在,得到的「缺 10 条」全是 DEC-218 退役的档案家族
    (`l1_facts.assemble_l1` / `l2_triggers.*` / `dossier_tools.*`),连续多日把 18:20 日报与
    `wiring_audit` 日志刷成 WARNING,而没有一条是真的断线。`audit_all` 早就跳过 retired 行,
    事实面与探针面在这里对齐。守卫 `tests/integration/test_wiring_registry.py::test_code_facts_skip_retired_wires`。
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT producer_ref AS r FROM wiring_registry WHERE status <> 'retired' "
            "UNION SELECT consumer_ref FROM wiring_registry WHERE status <> 'retired'"
        )
        raw = [str(r["r"]) for r in cur.fetchall()]
    return sorted({x for x in raw if parse_fact_key(x) is not None})


def scan_code_facts(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    """扫全部待核事实并落 `code_facts` · 返 {n, present, absent}."""
    keys = collect_fact_keys(conn)
    n_present = 0
    absent: list[str] = []
    for key in keys:
        parsed = parse_fact_key(key)
        if parsed is None:  # collect 已过滤,防御性分支
            continue
        kind, path, needle = parsed
        present, detail = check_fact(kind, path, needle)
        if present:
            n_present += 1
        else:
            absent.append(key)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO code_facts (fact_key, kind, present, detail, scanned_at)
                VALUES (%s, %s, %s, %s, now())
                ON CONFLICT (fact_key) DO UPDATE SET
                    kind = EXCLUDED.kind, present = EXCLUDED.present,
                    detail = EXCLUDED.detail, scanned_at = now()
                """,
                (key, kind, present, Jsonb(detail)),
            )
    # 🔴 **删掉不再被任何 wire 声明的事实行**(2026-08-29 · DEC-203 第 2 步现查抓到)
    #
    # 病:本函数只 INSERT/UPDATE,从不删 ⇒ 一条 wire 改了 ref 或退役之后,
    # 它的旧 fact 行**永远留在表里**。后果不是多一行数据,是**报警变毒**:
    # 真核当日表里 10 行而 wire 只声明 9 条,那条幽灵行(`不得两轨同时下注` ——
    # 轨已随 DEC-203 解除、替代表述已另立一条并且是绿的)会一直被算进「事实不存在」,
    # 于是这条告警**永远红着**,而红的原因是一个已经不存在的声明。
    # 🔑 一个永远红的告警和一个永远绿的守卫同样坏:两者都让人不再看它。
    #
    # 幂等:每次扫描以 `collect_fact_keys` 为准整表对齐(它自己就来自 `wiring_registry`,
    # 是自描述的,没有第二份清单会漂)。
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM code_facts WHERE NOT (fact_key = ANY(%s)) RETURNING fact_key", (keys,)
        )
        pruned = [str(r["fact_key"] if isinstance(r, dict) else r[0]) for r in cur.fetchall()]
    if pruned:
        logger.info(f"code_facts · 清掉 {len(pruned)} 条已无 wire 声明的幽灵事实行 · {pruned[:5]}")
    if absent:
        logger.warning(
            f"code_facts · {len(absent)}/{len(keys)} 条事实**不存在**(接线的一端没了)· "
            f"首条 {absent[0][:140]}"
        )
    else:
        logger.info(f"code_facts · {len(keys)} 条事实全部在位")
    return {"n": len(keys), "present": n_present, "absent": absent, "pruned": pruned}


#: 🔴 `rule` / `promise` 类 wire 的标准探针模板 —— 两端都查 `code_facts`,
#:   且**必须带 scanned_at 窗口**:扫描器停了 ⇒ 事实过期 ⇒ 两端返假 ⇒ wire 判红。
#:   「扫描器自己死了」不许表现为「一切正常」(本项目反复栽的恒绿形态)。
CODE_FACT_PROBE = """
SELECT coalesce((SELECT present FROM code_facts
                  WHERE fact_key = {producer!r}
                    AND scanned_at::date BETWEEN %(win_start)s AND %(win_end)s), false)
         AS producer_alive,
       coalesce((SELECT present FROM code_facts
                  WHERE fact_key = {consumer!r}
                    AND scanned_at::date BETWEEN %(win_start)s AND %(win_end)s), false)
         AS consumer_alive,
       jsonb_build_object('producer_fact', {producer!r}, 'consumer_fact', {consumer!r},
                          'last_scan', (SELECT max(scanned_at) FROM code_facts)) AS detail
"""


def code_fact_probe(producer_fact: str, consumer_fact: str) -> str:
    """生成一条 rule/promise wire 的窗口式探针(反证由 0174 自动派生)."""
    return CODE_FACT_PROBE.format(producer=producer_fact, consumer=consumer_fact)


__all__ = [
    "CODE_FACT_PROBE",
    "FACT_PREFIXES",
    "check_fact",
    "code_fact_probe",
    "collect_fact_keys",
    "parse_fact_key",
    "scan_code_facts",
]
