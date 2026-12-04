"""在用规则总表生成器 —— `docs/generated/RULES.md`(2026-10-29 · DEC-314 B-1 · 设计稿 D1).

单一真相 = `config/rule_registry.yaml`;本文件只把它排成人读的样子:「最新设计是什么」的唯一读处
(用户与每个会话读这里 · 不再翻 DEC 链拼)。**机器生成勿手改** —— 改规则改登记表,再跑本脚本。

分组按 key 前缀(第一个点之前那段)· 映射 = 下面 `GROUPS`(新前缀没归组 ⇒ 落「未归组」并在 `--check` 提示,不红):
  下注        夜里裁决:候选面 · 段位 · 庭的举证 · 腿型 · 仓位 · 五件套 · 兑现窗 · 红旗 · 追高
  执行        白天执行官:授权 · 到价 · 快核底线 · 环境档 · 止损 / 卖出 · 哨兵 · T+1
  研究与线    研判场 / 方向图 / 线状态 / 尺度 / 点火触发器 / 知识库
  记分与元规则 周会读数 · 数据纪元 · 判据五件 · 数据源 · 载体与拓扑 · 哲学层落点

每条印:title · 现行说法 · DEC 链 · 执行点 · 原语 · 退役说法 / 句式条数 · 复审日。

用法:
    uv run python scripts/gen_rules_doc.py            # 写 docs/generated/RULES.md
    uv run python scripts/gen_rules_doc.py --check    # 只核 · 与登记表不一致 / 文件缺 ⇒ exit 1
    uv run python scripts/gen_rules_doc.py --selftest
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "config" / "rule_registry.yaml"
OUT = ROOT / "docs" / "generated" / "RULES.md"

#: (组名, 一句话, key 前缀)—— 顺序即文件里的顺序
GROUPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "下注",
        "夜里裁决:候选面 · 段位 · 庭的举证 · 腿型 · 仓位 · 五件套 · 兑现窗 · 红旗 · 追高",
        (
            "face", "facts", "bclass", "phase", "court", "prerank", "plan", "leg", "buy",
            "sizing", "gates", "content", "crowding", "hot_money", "realize", "chase",
            "redflag", "confidence", "track", "prior", "night",
        ),
    ),
    (
        "执行",
        "白天执行官:授权 · 到价 · 快核底线 · 环境档 · 止损 / 卖出 · 哨兵 · T+1",
        (
            "desk", "etf", "arrival", "auction", "tail_confirm", "bench", "floors", "env", "cash",
            "stop", "sell", "holding", "sentinel", "t1", "trigger", "exec", "book", "playbook", "hint",
        ),
    ),
    (
        "研究与线",
        "研判场 / 方向图 / 线状态 / 尺度 / 点火触发器 / 知识库",
        (
            "line", "radar", "readings", "scale", "direction", "label", "stress", "mainline",
            "research", "icr", "ignition", "kb", "state", "judge", "cluster", "board", "rank", "seesaw", "market",
        ),
    ),
    (
        "记分与元规则",
        "周会读数 · 数据纪元 · 判据五件 · 数据源 · 载体与拓扑 · 哲学层落点",
        (
            "weekly", "score", "reading", "meta", "data", "carrier", "topology", "philosophy",
            "aggressive", "challenge", "identity", "era", "lookback",
        ),
    ),
)  # fmt: skip
UNGROUPED = "未归组"


def group_of(key: str) -> str:
    """纯函数:key → 组名(按第一个点之前的前缀)."""
    pre = key.split(".", 1)[0]
    for name, _desc, prefixes in GROUPS:
        if pre in prefixes:
            return name
    return UNGROUPED


def _one(s: Any) -> str:
    return " ".join(str(s or "").split())


def render(rules: list[dict[str, Any]], mechs: list[dict[str, Any]] | None = None) -> str:
    """纯函数:登记表 → RULES.md 全文(确定性 · 不带生成时刻,`--check` 才能逐字比)."""
    mechs = mechs or []
    n_in = sum(1 for r in rules if r.get("status") == "in_force")
    n_ret = len(rules) - n_in
    by_group: dict[str, list[dict[str, Any]]] = {}
    for r in rules:
        by_group.setdefault(group_of(str(r["key"])), []).append(r)
    order = [g for g, _d, _p in GROUPS] + [UNGROUPED]
    desc = {g: d for g, d, _p in GROUPS}
    desc[UNGROUPED] = "key 前缀还没归组 —— 在 `scripts/gen_rules_doc.py` 的 GROUPS 补一行"
    lines = [
        f"# 在用规则总表 · 在用 {n_in} 条 · 退役 {n_ret} 条",
        "",
        "> 🤖 **机器生成 · 请勿手改** —— 单一真相 = `config/rule_registry.yaml`(DEC-314 B-1:规则只有一个家)。",
        "> 生成命令 `uv run python scripts/gen_rules_doc.py` · 核 `--check`。改规则 = 改登记表 → 重生成 → `gen_rule_blocks.py` 刷各载体生成块。",
        "> 「最新设计是什么」读这里;为什么这么定读 `dec` 链上的 DEC 档案。执行点 = 代码里挂 `# rule:<key>` 的函数(`audit_rule_registry` 核)。",
        "",
        "| 组 | 管什么 | 条数 |",
        "|---|---|--:|",
    ]
    for g in order:
        if by_group.get(g):
            lines.append(f"| {g} | {desc[g]} | {len(by_group[g])} |")
    for g in order:
        rs = by_group.get(g)
        if not rs:
            continue
        lines += ["", f"## {g}", "", f"> {desc[g]}"]
        for r in sorted(rs, key=lambda x: str(x["key"])):
            key = str(r["key"])
            mark = "🪦 " if r.get("status") == "retired" else ""
            enf = [str(e) for e in r.get("enforced_at") or []]
            prims = [str(p) for p in r.get("primitives") or []]
            n_ph = len(r.get("retired_phrases") or [])
            n_pt = len(r.get("retired_patterns") or [])
            lines += [
                "",
                f"### {mark}`{key}` · {_one(r.get('title')) or '(无 title)'}",
                "",
                f"- **现行说法**:{_one(r.get('text'))}",
                f"- **DEC 链**:{_one(r.get('dec')) or '—'}",
                "- **执行点**:"
                + (" · ".join(f"`{e}`" for e in enf) if enf else "—(未登记代码执行点)"),
            ]
            if prims:
                lines.append("- **原语**:" + " · ".join(f"`{p}`" for p in prims))
            lines.append(
                f"- **退役说法** {n_ph} 句 · **退役句式** {n_pt} 条 · **复审**:{_one(r.get('reviewed_on')) or '未复审'}"
            )
    if mechs:
        lines += [
            "",
            "## 已退役机制族(承诺句挂在这些制度上即红 · `audit_rule_registry` ⑤)",
            "",
            "| key | 制度 | 退役于 | 现在由 |",
            "|---|---|---|---|",
        ]
        for m in mechs:
            cells = [
                _one(m.get(f)).replace("|", "/") for f in ("key", "name", "retired_by", "successor")
            ]
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def _load(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return list(data.get("rules") or []), list(data.get("retired_mechanisms") or [])


def run(*, check: bool, registry: Path = REGISTRY, out: Path = OUT) -> list[str]:
    rules, mechs = _load(registry)
    text = render(rules, mechs)
    probs: list[str] = []
    ung = sorted({str(r["key"]) for r in rules if group_of(str(r["key"])) == UNGROUPED})
    if check:
        cur = out.read_bytes().decode("utf-8").replace("\r\n", "\n") if out.exists() else None
        if cur is None:
            probs.append(f"{out.name} 不存在 ⇒ 跑 uv run python scripts/gen_rules_doc.py")
        elif cur != text:
            probs.append(
                f"{out.name} 与登记表不一致(登记表改了没重生成,或被手改)⇒ 跑 gen_rules_doc.py"
            )
    else:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(text.encode("utf-8"))
    if ung:
        print(f"  ⚠️ 未归组的 key {len(ung)} 条(GROUPS 补前缀):{' · '.join(ung)}")
    return probs


def _selftest() -> int:
    reg = (
        "rules:\n"
        "  - key: court.a\n    title: 庭甲\n    status: in_force\n    dec: DEC-1\n    text: 现行 甲\n"
        "    enforced_at: ['src/x.py::f']\n    primitives: [GATE]\n    retired_phrases: [旧甲, 旧乙]\n"
        "    reviewed_on: 2026-10-29\n"
        "  - key: desk.b\n    title: 执行乙\n    status: in_force\n    dec: DEC-2\n    text: 现行乙\n"
        "  - key: zzz.c\n    title: 新前缀\n    status: in_force\n    dec: DEC-3\n    text: 丙\n"
        "  - key: meta.d\n    title: 旧元\n    status: retired\n    dec: DEC-4\n    text: 丁\n"
        "retired_mechanisms:\n"
        "  - {key: mech.x, name: 预注册, retired_by: DEC-226, successor: 直接上线, hang_phrases: [x]}\n"
    )
    with tempfile.TemporaryDirectory() as td:
        r = Path(td)
        rp, op = r / "reg.yaml", r / "out" / "RULES.md"
        rp.write_text(reg, encoding="utf-8")
        missing = run(check=True, registry=rp, out=op)
        run(check=False, registry=rp, out=op)
        text = op.read_text(encoding="utf-8")
        clean = run(check=True, registry=rp, out=op) == []
        rp.write_text(reg.replace("现行乙", "改过的乙"), encoding="utf-8")
        stale = run(check=True, registry=rp, out=op)
    order_ok = (
        text.index("## 下注")
        < text.index("## 执行")
        < text.index("## 记分与元规则")
        < text.index("## 未归组")
    )
    content_ok = all(
        s in text
        for s in (
            "机器生成 · 请勿手改",
            "单一真相 = `config/rule_registry.yaml`",
            "在用 3 条 · 退役 1 条",
            "**现行说法**:现行 甲",
            "`src/x.py::f`",
            "**原语**:`GATE`",
            "**退役说法** 2 句 · **退役句式** 0 条 · **复审**:2026-10-29",
            "### 🪦 `meta.d`",
            "| mech.x | 预注册 | DEC-226 | 直接上线 |",
        )
    )
    ok = len(missing) == 1 and clean and len(stale) == 1 and order_ok and content_ok
    print(
        f"selftest · {'✅' if ok else '🔴'} 文件缺 / 过期各抓一次 {len(missing)}/{len(stale)} · 重生成后一致 {clean} · "
        f"分组顺序(下注 → 执行 → 记分 → 未归组){order_ok} · 必印字段 {content_ok}"
    )
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    probs = run(check=a.check)
    for p in probs:
        print(f"  🔴 {p}")
    print(f"在用规则总表 · {'核' if a.check else '写'} · 问题 {len(probs)}")
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
