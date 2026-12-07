#!/usr/bin/env python
"""接线硬闸 · 生产实况检查(治本件三出口之三 · 用户 2026-08-29 拍板)

## 为什么这是脚本而不是 pytest

`guard_not_prod_during_pytest` 硬拦 pytest 连生产库 ⇒ 一个只跑测试库的
「no-dead-wire」断言在 CI 上**恒绿**,而测试库里根本没有生产数据。
那正是 `src/db/wiring.py` 要治的病本身(铁律 38⑤:一个永远绿的守卫,
和没有守卫在 CI 上长得一模一样,而前者更坏)。

⇒ **机制**归 pytest(`tests/integration/test_wiring_registry.py`),
**实况**归本脚本。两者都在,缺一个就是假绿。

## 判红三类

**第一段 · 接线(与 `read_gate_violations` 单一真相)**
1. `status ∈ {never_wired, dead_producer, dead_consumer}` —— **新增断线,零容忍**
2. `status='grandfathered'` 且 `waiver_until < today` —— **存量到期未清**

**第二段 · 躺着的枚举(DEC-203 第 2 步加 · 2026-08-29)**

   为什么这一条在脚本里而不在 pytest 里:历史行**只存在于生产库**,
   而 `guard_not_prod_during_pytest` 硬拦 pytest 连生产 ⇒ 写在 pytest 里
   只有「测试库空表恒红」或「空表就 skip 恒绿」两种结局,两种都比没有更坏。
   结构性那半(豁免清单 ⊆ 白名单 / 两清单不重叠 / 活口 ⊆ L2 注册表)仍在
   `tests/integration/test_dossier_queue_reason_whitelist.py`。

## 用法

    uv run python scripts/check_wiring_gate.py            # 读当前状态(不跑探针 · 快)
    uv run python scripts/check_wiring_gate.py --refresh  # 先跑一遍探针再判(慢 · 准)

退出码:0 = 无违规 · 1 = 有违规 · 2 = 脚本自身出错(**不许当成 0**)。
"""

from __future__ import annotations

import contextlib
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# 🔴 Windows 默认控制台是 GBK ⇒ 打印 ✅/🔴 会抛 `UnicodeEncodeError`,
#    **而那个异常发生在「判完之后的那一行 print」上** ⇒ traceback 让脚本以 exit 1 结束
#    = 一次「无违规」的运行被报成「有违规」,且**失败路径与 exit 2 路径也一起被打掉**
#    ⇒ 本脚本 docstring 里「2 = 脚本自身出错不许当成 0」的三态区分**当场失效**。
#    施工首跑真踩到(2026-08-29)。一行 reconfigure 收口,不靠调用方记得设 PYTHONIOENCODING。
for _s in (sys.stdout, sys.stderr):
    # 非 TextIO(被重定向/被捕获)⇒ 不强求
    with contextlib.suppress(AttributeError, ValueError):
        _s.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]


def main() -> int:
    refresh = "--refresh" in sys.argv
    today = date.today()
    try:
        from src.db.pool import db_session
        from src.db.wiring import read_gate_violations, read_summary

        if refresh:
            from src.fetch.wiring_audit import run_wiring_audit

            run_wiring_audit(today)
        with db_session() as conn:
            summary = read_summary(conn, today=today)
            violations = read_gate_violations(conn, today=today)
    except Exception as e:  # noqa: BLE001 · 脚本自身出错必须与「无违规」区分开
        print(f"[wiring-gate] 🔴 脚本自身出错(退出码 2,不等于通过)· {type(e).__name__}: {e}")
        return 2

    counts = summary["counts"]
    print(
        f"[wiring-gate] 在册 {summary['total']} · "
        + " · ".join(f"{k} {v}" for k, v in sorted(counts.items()))
    )
    if summary["next_waiver_due"]:
        print(f"[wiring-gate] 存量豁免最近到期日:{summary['next_waiver_due']}")
    if not violations:
        print("[wiring-gate] ✅ 无违规")
        return 0
    if not violations:
        return 1
    print(f"[wiring-gate] 🔴 {len(violations)} 条违规:")
    for v in violations:
        why = v.get("probe_error") or f"{v['producer_ref']} → {v['consumer_ref']}"
        due = f" · 豁免已于 {v['waiver_until']} 到期" if v.get("waiver_until") else ""
        print(f"  - [{v['status']}] {v['wire_id']}(declared_by={v['declared_by']}){due}")
        print(f"      {str(why)[:200]}")
    print(
        "[wiring-gate] 处置:修好接线,或(仅存量)登记 grandfathered + 到期日 + 理由。"
        "**不许直接改 status 蒙混** —— DB CHECK 会拦,且 18:15 体检次日会把它改回来。"
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
