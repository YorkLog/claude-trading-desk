"""常量级「对象集」死对象巡检(`pending_work#261` 第二段 · 2026-08-30)

## 病:检查器盯着一个已经死掉的对象,而它永远是绿的

第一段(`gen_system_map.collect_checkers`)已经能报**文件级**死对象:
判读文本提到的模块文件不存在 ⇒ `ORPHAN`。
但**常量粒度**盖不到 —— 一个 dict 的**键**就是它要盯的对象名:

```python
_STUCK_MINUTES_BY_TASK = {"mainline_review": 180, "daily_council": 180, ...}
```

任务改名或删除之后,那个键**不会报错、不会红、不会少一行日志** ——
watchdog 只是**永远不再为它响**,而台账上看着「它在被盯着」。
这与 `dead_leg_live_plan`(腿已死而单还活着 = 假的可执行性)是同一个形状,
只是发生在常量里。

🔑 **2026-08-30 抓到的真实实例**(本检查器的直接动机):
`shortlist_daily.score`(档案分)被 DEC-202 宣告退役、值恒 NULL(08-28 实测 0/289),
**却仍是两处生产排序的键**,而卡面印「档案分 —」——
看起来像缺一个数,不像一个死掉的排序键。文件级检查器看不见它。

## 判据:三问都要过(与铁律 38⑤ 同格式)

1. **对象还在不在**:键/元素指向的 task / table / column / job 是否仍存在;
2. **反向自测**:喂一个含死元素的假常量,必须抓得住(否则是恒绿死守卫);
3. **不许恒空**:注册表为空 ⇒ 自身报错(一个什么都不检的检查器 = 假绿)。

只读 · 零副作用 · 退出码 0/1。
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

#: 注册表 —— (模块, 常量名, 对象种类, 取元素的函数)
#: 🔴 加新条目 = 承诺「这个常量的每个元素都是一个应当存在的活对象」。
#:    写不出这句承诺,就说明它不是对象集(例如纯阈值表),别加进来。
_REGISTRY: tuple[tuple[str, str, str, str], ...] = (
    ("src.analytics.realization", "DEADLINE_ACTION", "realize_basis", "keys"),
    # 🔴 DEC-214 C-1/C-3(2026-09-03):`RISK_BUDGET_PCT_BY_TRACK` / `_SINGLE_CAP_BY_TRACK`
    #    / `_TRACK_CAP` 三张按轨切换的表**全部退役**(分别拉平为 `RISK_BUDGET_PCT` 单值 /
    #    `SINGLE_CAP` 单值 / 整删)⇒ 它们不再是「对象集」,本表无行可登记。
    #    别把单值常量加回本表:本检查问的是「这个集合的键跟不跟得上 track 全集」,
    #    而单值常量没有键。
)

# 🔴 `track` 这一「对象种类」随 DEC-214 C-1/C-3 退役(2026-09-03):
#    三张按轨切换的常量表(`RISK_BUDGET_PCT_BY_TRACK` / `_SINGLE_CAP_BY_TRACK` / `_TRACK_CAP`)
#    全部拉平或整删 ⇒ **本注册表里再没有 kind='track' 的条目**,这个提供者不可达。
#    ⚠️ 不留一个不可达的提供者:留着它等于对下一个人说「可以再注册一个按轨的常量集」,
#       而那正是 DEC-214 §1.3「没有任何按带切换的常量」要拆掉的东西。
#    将来若真需要轨集合,唯一真相是 `src.analytics.realization.TRACKS`(别在这里再抄一份)。


def _elements(obj: Any, how: str) -> list[str]:
    if how == "keys":
        return [str(k) for k in obj]
    if how.startswith("dicts:"):
        field = how.split(":", 1)[1]
        return [str(d[field]) for d in obj if isinstance(d, dict) and field in d]
    raise ValueError(how)


def _live_tasks() -> set[str]:
    """现役 Cowork 任务名 = Layer3 spec 目录(铁律 31 v4:业务逻辑住 git)."""
    base = _ROOT / "cowork-projects-source" / "scheduled-tasks"
    return {p.name for p in base.iterdir() if p.is_dir() and not p.name.startswith("_")}


def _live_tables() -> set[str]:
    from src.db.pool import db_session

    with db_session() as conn:
        cur = conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
        )
        return {
            str(next(iter(r.values())) if isinstance(r, dict) else r[0]) for r in cur.fetchall()
        }


def _live_bases() -> set[str]:
    from src.analytics.realization import REALIZE_BASES

    return set(REALIZE_BASES)


def _resolve(kind: str) -> set[str]:
    return {
        "task": _live_tasks,
        "table": _live_tables,
        "realize_basis": _live_bases,
    }[kind]()


def audit(registry: tuple[tuple[str, str, str, str], ...] = _REGISTRY) -> list[dict[str, Any]]:
    """返回死对象清单 · 空 = 全绿."""
    if not registry:
        raise AssertionError("注册表为空 —— 一个什么都不检的检查器 = 假绿(判据 3)")
    live_cache: dict[str, set[str]] = {}
    dead: list[dict[str, Any]] = []
    for mod_name, const_name, kind, how in registry:
        mod = importlib.import_module(mod_name)
        if not hasattr(mod, const_name):
            dead.append(
                {
                    "module": mod_name,
                    "constant": const_name,
                    "element": "(常量本身已不存在)",
                    "kind": kind,
                }
            )
            continue
        if kind not in live_cache:
            live_cache[kind] = _resolve(kind)
        live = live_cache[kind]
        for el in _elements(getattr(mod, const_name), how):
            if el not in live:
                dead.append(
                    {"module": mod_name, "constant": const_name, "element": el, "kind": kind}
                )
    return dead


def _selftest() -> None:
    """🔴 反向自测(铁律 38⑤):喂真实犯案形态,必须抓得住."""
    import types

    fake = types.ModuleType("_fake_const_mod")
    # 后者 2026-08-30 真删的任务 · setattr 而非属性赋值:mypy 不认动态模块属性
    setattr(fake, "FAKE_BY_TASK", {"daily_council": 1, "r1_leader_discovery": 2})  # noqa: B010
    sys.modules["_fake_const_mod"] = fake
    hits = audit((("_fake_const_mod", "FAKE_BY_TASK", "task", "keys"),))
    assert any(h["element"] == "r1_leader_discovery" for h in hits), "抓不住已删任务 = 恒绿死守卫"
    assert not any(h["element"] == "daily_council" for h in hits), "误报活任务"
    # 常量整体消失也要报
    hits2 = audit((("_fake_const_mod", "NOT_THERE", "task", "keys"),))
    assert hits2 and "常量本身已不存在" in hits2[0]["element"]
    # 空注册表必须自己报错(判据 3)
    try:
        audit(())
    except AssertionError:
        pass
    else:  # pragma: no cover
        raise AssertionError("空注册表没有自报 = 判据 3 失效")
    print("[selftest] OK · 抓得住死元素 / 不误报活元素 / 常量消失报 / 空注册表自报")


def main() -> int:
    if "--selftest" in sys.argv:
        _selftest()
        return 0
    dead = audit()
    print(f"常量对象集巡检 · 注册 {len(_REGISTRY)} 个常量 · 死对象 {len(dead)} 个")
    for d in dead:
        print(f"  [DEAD] {d['module']}.{d['constant']} → {d['kind']} '{d['element']}' 已不存在")
    if dead:
        print(
            "\n🔴 死对象 = 检查器/判据盯着一个不存在的东西 ⇒ 它永远不会为那个对象报警,"
            "而台账上看着它在被盯着。处置:改名对齐 / 删除该元素 / 若对象是有意退役,"
            "在常量旁写明并从集合里移除。"
        )
    return 1 if dead else 0


if __name__ == "__main__":
    raise SystemExit(main())
