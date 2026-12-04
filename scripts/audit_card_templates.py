"""飞书卡 template 分类全量终审表(只读 · 零副作用 · DEC-200 §5.6c 固化)

## 为什么固化(43.2:换载体,不加纪律)

2026-08-21 卡片分类正名(DEC-200 §5.6/5.6b/5.6c)三轮共修 36 处,终审靠一段
heredoc 临时脚本拉 63 处逐点过 —— 临时脚本会丢,下次审计的人只能重写一个更差的。
本脚本 = 那张终审表的固化:**审计飞书卡分类时先跑它**,拿全量调用点(template +
函数 + 真实卡标题)逐行人工裁语义,而不是 grep 撞运气。

## 八类语义(单一真相 = src/feishu/cards.py 两张映射表,此处只是速查)

  H ⚡执行   = 0-LLM 机械核对已过、现在照做(卡二/卡三/执行卡/执行复核/未执行重推)
  C 💡机会   = 线索与裁决,还要等扳机(下注单/预案/深研/做T参考/advisory 到价)
  A 🚨异动   = 盘中事件(异动卡/事件哨兵)
  F 🛡️风险报告 = 持仓风险动作(卡一/裸奔/阶梯/止损退潮/保险丝/冻结/降级)
  B 📰信息   = 可后看(打新/冲正/研究复盘产物)
  D 🔧系统   = 运维族(原「情绪/Hook」已死 · 2026-08-21 正名)
  E 📅定时   = 日历提醒(激进期/DST/月度研发)
  G 🔄反转备忘录 = 预留(当前 0 调用)

⚠️ Cowork 产物推送不走 CardPayload 直调 —— 它走 `scripts/cowork_outputs_pusher.py`
的 `_PRIORITY_MAP` 四档(decision/tenbagger→C · risk→F · data→B),本脚本一并打印。

用法:uv run python scripts/audit_card_templates.py
"""

from __future__ import annotations

import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")  # type: ignore[union-attr]

_LABEL = {
    "A": "异动",
    "B": "信息",
    "C": "机会",
    "D": "系统",
    "E": "定时",
    "F": "风险报告",
    "G": "反转",
    "H": "执行",
}
_ORDER = {k: n for n, k in enumerate("HCAFBDEG")}


def collect() -> list[tuple[str, str, int, str, str]]:
    rows: list[tuple[str, str, int, str, str]] = []
    files: list[Path] = []
    for base in ("src", "scripts"):
        files += [
            p
            for p in (ROOT / base).rglob("*.py")
            if "archive" not in str(p) and "pycache" not in str(p)
        ]
    for p in files:
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        fn = ""
        for i, line in enumerate(lines, 1):
            m = re.match(r"\s*def (\w+)", line)
            if m:
                fn = m.group(1)
            tm = re.search(r'template="([A-H])"', line)
            if tm:
                title = ""
                for j in range(i, min(len(lines), i + 8)):
                    t = re.search(r'title=f?"([^"]{0,60})', lines[j])
                    if t:
                        title = t.group(1)
                        break
                rows.append((tm.group(1), str(p.relative_to(ROOT)), i, fn, title))
    return rows


def main() -> None:
    rows = sorted(collect(), key=lambda r: (_ORDER.get(r[0], 9), r[1], r[2]))
    cur = None
    for t, path, ln, fn, title in rows:
        if t != cur:
            cur = t
            print(f"\n══ {t} [{_LABEL[t]}] ══")
        print(f"  {path}:{ln:5d}  {fn:42s} {title[:55]}")
    print(f"\n共 {len(rows)} 处(CardPayload 直调)")
    print("\n── Cowork 产物推送四档(scripts/cowork_outputs_pusher.py::_PRIORITY_MAP)──")
    sys.path.insert(0, str(ROOT))
    from scripts.cowork_outputs_pusher import _PRIORITY_MAP, _TASK_PRIORITY

    for tier, (tpl, urg, emoji) in _PRIORITY_MAP.items():
        tasks = sorted(k for k, v in _TASK_PRIORITY.items() if v == tier)
        print(f"  {tier:10s} → {tpl} [{_LABEL[tpl]}] {urg:7s} {emoji} · {', '.join(tasks)}")
    print(
        "\n审计法:逐行问「这张卡的语义与它的分类标签一致吗」——"
        "语义速查见本脚本 docstring;单一真相 = src/feishu/cards.py 两张映射表。"
    )


if __name__ == "__main__":
    main()
