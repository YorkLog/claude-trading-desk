"""读数字典生成件 · `config/reading_dictionary.yaml` → `docs/generated/READINGS.md`(重大修复 W1b · 2026-11-23).

只读字典、只写一个 markdown(默认 `docs/generated/READINGS.md` · `--out <路径>` 改写到别处 · `--stdout` 印到屏幕)。
生成件不进提交(派工单 WO-W1b §三 第 2 组:只提交脚本);字典本身是单一真相,改说法改 yaml,别手改生成件。
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.core import reading_dictionary as rd  # noqa: E402

DEFAULT_OUT = _ROOT / "docs" / "generated" / "READINGS.md"

_PREFIX_CN = {"account": "账户卡", "market": "市场卡", "line": "线卡", "stock": "票卡"}
_EMERGENCY_CN = {"yes": "有", "no": "无", "derived": "派生"}


def _cell(x: Any) -> str:
    s = "—" if x is None or x == "" else str(x)
    return s.replace("|", "\\|").replace("\n", " ")


def _tol(e: Mapping[str, Any]) -> str:
    t = rd.tolerance_for(e)
    if t is None:
        return "推不出"
    k, v = str(t["kind"]), t.get("value")
    if k == "exact":
        txt = "必须相等"
    elif k == "rel":
        txt = f"±{float(v or 0) * 100:g}%"
    elif k == "minutes":
        txt = f"±{v} 分钟"
    elif k == "abs":
        txt = f"±{v}"
    elif k == "rel_or_abs":
        txt = f"±max({float(v or 0) * 100:g}%, {t.get('floor')})"
    elif k == "norm_exact":
        txt = "归一后相等(去空白 · 不分大小写)"
    elif k == "presence":
        txt = "只核有值(不比内容)"
    else:
        txt = k
    return txt + ("(按单位缺省)" if t.get("inferred") else "")


def render(data: Mapping[str, Any] | None = None) -> str:
    d = rd.load() if data is None else data
    rs = rd.readings(d)
    fams = rd.families(d)
    out = [
        "# 读数字典(生成件 · 勿手改 · 源 `config/reading_dictionary.yaml` · 生成器 `scripts/gen_readings_doc.py`)",
        "",
        f"> 共 {len(rs)} 条(其中源表还没建、标 planned 的 {sum(1 for e in rs.values() if e.get('planned'))} 条)· 同义族 {len(fams)} 个。"
        "读数格形状见 W0-SPEC §1.1 · 读口 `src/core/reading_dictionary.py` · 检查器 `scripts/audit_reading_dictionary.py`。",
        "",
    ]
    for p in rd.KEY_PREFIXES:
        group = {k: e for k, e in sorted(rs.items()) if k.startswith(p + ".")}
        if not group:
            continue
        out += [
            f"## {_PREFIX_CN[p]}(`{p}.*` · {len(group)} 条)",
            "",
            "| 键 | 人话名 | 答什么 | 改变哪个决定 | 源 | 单位 · 分母 | 截点 | 缺位 | 样本单位 | 保鲜 | 应急口 | 容差 | 不能判 | 依据 | 同义族 |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for k, e in group.items():
            mr = e.get("missing_rule") or {}
            miss = f"{' / '.join(mr.get('values') or [])}:{mr.get('when') or ''}"
            src = str(e.get("source")) + (f"(planned · {e['planned']})" if e.get("planned") else "")
            fm = e.get("fresh_minutes")
            out.append(
                "| "
                + " | ".join(
                    _cell(x)
                    for x in (
                        f"`{k}`",
                        e.get("name"),
                        e.get("answers"),
                        e.get("changes"),
                        f"`{src}`",
                        f"{e.get('unit')} · {e.get('denominator')}",
                        e.get("as_of_rule"),
                        miss,
                        e.get("sample_unit"),
                        "夜版" if fm is None else f"{fm} 分钟",
                        _EMERGENCY_CN.get(str(e.get("emergency")), e.get("emergency")),
                        _tol(e),
                        e.get("cannot_judge"),
                        e.get("basis"),
                        e.get("synonym_family"),
                    )
                )
                + " |"
            )
        out.append("")
    if fams:
        out += ["## 同义族(每族一个正口 · 其余标与正口差在哪)", ""]
        for fk, f in sorted(fams.items()):
            out += [
                f"### `{fk}` · {f.get('question')} · 正口 `{f.get('canonical')}`",
                "",
                f"> 为什么是它:{f.get('canonical_why') or '—'}",
                "",
                "| 成员 | 读数键 | 定义位置 | 单位 | 分母 | 正口 | 与正口差在哪 |",
                "|---|---|---|---|---|---|---|",
            ]
            for m in f.get("members") or []:
                out.append(
                    "| "
                    + " | ".join(
                        _cell(x)
                        for x in (
                            m.get("name"),
                            f"`{m['key']}`" if m.get("key") else None,
                            m.get("defined_at"),
                            m.get("unit"),
                            m.get("denominator"),
                            "✅" if m.get("canonical") is True else "",
                            m.get("differs"),
                        )
                    )
                    + " |"
                )
            out.append("")
    return "\n".join(out).rstrip() + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if "--stdout" in argv:
        sys.stdout.write(text)
        return 0
    out = DEFAULT_OUT
    if "--out" in argv:
        out = Path(argv[argv.index("--out") + 1])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"写 {out} · {text.count(chr(10))} 行")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
