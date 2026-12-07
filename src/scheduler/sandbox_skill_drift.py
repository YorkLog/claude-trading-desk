"""技能插件漂移**日跑**(DEC-258 换靶)—— 治「改了 skill 源却没重建插件 / 没更新已装,而定时会话读到旧的不报错」.

> 🔴 2026-10-02 DEC-258:靶从 git↔zip↔沙箱 换成 git↔市场插件目录↔已装插件缓存(Claude Code 定时会话真读的那份)。
> 下面的「病」段是建它时(Cowork 时代)的实证,机制同构,原文保留。

## 病(2026-09-03 实证 · 又是我自己造的)

铁律 40.1 写着:「改 skill 源 → `backups/skills_global/` → **repackage** → **用户传沙箱**」。
这条链有**三个载体、两个人工动作**,而 `scripts/verify_sandbox_skills.py`(DEC-127 · 2026-06-11)
早就能做端到端三方核验 —— 🔴 **但它的触发方式是散文:「⚠️ 用户重传 zip 后必跑」。**

⇒ 2026-09-03 我在 D 轮 7.3(`40c19624` · 北京 14:26)改了
`clusters/review-attribution-comprehensive/reference/skill-47-monthly-audit.md`,
**没重打包**(zip 还是当天 10:50 的)、自然也没重传 ⇒
**沙箱里跑的是 7.3 之前的方法论,而没有任何东西会说一句**。
是本轮为回答「类似问题别的流程有没有」而主动普查才发现的。

🔑 铁律 43.1 高危三特征**全中**:跨载体(git → zip → 云端 → 沙箱)·
中间有人工动作 · **下游读到旧的不报错**。
🔑 铁律 43.2:一个动作若「零机器面」,漏是**必然**的 —— 此时该换载体,不是加纪律。

## 为什么是日跑而不是「打包时检查」

打包时检查抓不到「**没打包**」这件事 —— 与 `job_registration_drift` 同一个道理:
**一个守卫的触发条件,不能是「它要抓的那件事的反面」**。

## 判据

复用 `scripts/verify_sandbox_skills.py::verify_skill` 的**三方 SHA256**
(git 源 ↔ dist zip ↔ 沙箱 · CRLF 归一化),一个字不重写 ——
它已经把「zip≠git(没重打包)」与「沙箱≠zip(没传/sync 没拉)」分开了,
**而这两者处置不同**:前者归 Claude(跑 build),后者归用户(红线 8 · 传 zip)。

⚠️ **只报不动**:重打包会改 `dist/`,而「要不要现在打包」取决于源是不是改完了 ——
机器判不了那个。⇒ 报出来 + 说清哪一半归谁。
"""

from __future__ import annotations

from typing import Any

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("audit")


def run_sandbox_skill_drift() -> dict[str, Any]:
    """→ {status, checked, pass_n, drift:[{skill, detail, needs_rebuild, needs_update}]} · 只读.

    🔴 DEC-258(2026-10-02)换靶:三方 = **git 源 ↔ `cowork-marketplace/plugins/china-invest-skills/skills` ↔
    `~/.claude/plugins/.../china-invest-skills/<ver>/skills`**(Claude Code 定时会话真读的那份)。
    原 git↔zip↔沙箱 那条链随 Cowork 载体退役(`verify_sandbox_skills.py --cowork` 回滚窗手跑)。
    判据复用 `scripts/verify_sandbox_skills.py::verify_skill_plugin`,一个字不重写。
    """
    try:
        import sys
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from scripts.verify_sandbox_skills import (  # type: ignore[import-not-found]
            all_skill_names,
            installed_plugin_root,
            verify_skill_plugin,
        )
    except Exception as e:  # noqa: BLE001
        # 🔴 取不到 ≠ 没漂 —— 如实报 unknown,不返 ok
        logger.warning(f"技能插件漂移 · **本格判不出**(核验器不可用)· {type(e).__name__}: {e}")
        return {"status": "unknown", "why": f"{type(e).__name__}: {e}"}

    if installed_plugin_root() is None:
        logger.warning(
            "技能插件漂移 · **本格判不出**(installed_plugins.json 里没有本插件 · Claude Code 未装插件?)"
        )
        return {"status": "unknown", "why": "no_installed_plugin"}

    drift: list[dict[str, Any]] = []
    names = all_skill_names()
    for name in names:
        try:
            ok, detail = verify_skill_plugin(name, False)
        except Exception as e:  # noqa: BLE001 · 单个技能失败不拖垮全轮
            logger.warning(f"技能插件漂移 · {name} 核验异常 · {type(e).__name__}: {e}")
            continue
        if ok:
            continue
        blob = " ".join(detail)
        drift.append(
            {
                "skill": name,
                "detail": detail[:6],
                # 🔴 两半处置不同,必须分开报
                "needs_rebuild": ("市场≠git" in blob)
                or ("市场无" in blob)
                or ("市场插件目录缺失" in blob),
                "needs_update": ("已装≠市场" in blob)
                or ("已装无" in blob)
                or ("已装插件缺失" in blob),
            }
        )
    res = {
        "status": "drift" if drift else "ok",
        "checked": len(names),
        "pass_n": len(names) - len(drift),
        "drift": drift,
    }
    if drift:
        logger.critical(
            f"🔴 技能插件漂移 · {len(drift)}/{len(names)} 个技能三方不一致 ⇒ "
            f"**定时会话在跑旧版方法论**:{[d['skill'] for d in drift]} · "
            f"需重建插件(`scripts/build_marketplace_plugin.py`):"
            f"{[d['skill'] for d in drift if d['needs_rebuild']]} · "
            f"需更新已装(`claude plugin update china-invest-skills@china-invest-local`):"
            f"{[d['skill'] for d in drift if d['needs_update']]}"
        )
    else:
        logger.info(f"技能插件漂移 · 零漂({len(names)} 个技能 git↔市场↔已装 三方一致)")
    return res


def drift_lines(res: dict[str, Any] | None) -> list[str]:
    """18:20 运维日报的【技能插件】段 · **无命中也出一行**(沉默 = 这段不存在)。"""
    if res is None or res.get("status") == "unknown":
        why = (res or {}).get("why", "?")
        return [f"⚠️ 【技能插件】**本格判不出**({why})—— 不等于「没漂」"]
    if res["status"] == "ok":
        return [f"【技能插件】{res['checked']} 个技能 git↔市场↔已装 三方一致"]
    out = [
        f"🔴 【技能插件】{len(res['drift'])}/{res['checked']} 个三方不一致 ⇒ "
        f"**定时会话在跑旧版方法论**(改了源没重建 / 没更新,而会话读到旧的不报错):"
    ]
    for d in res["drift"]:
        who = []
        if d.get("needs_rebuild"):
            who.append("重建插件 build_marketplace_plugin")
        if d.get("needs_update"):
            who.append("claude plugin update")
        out.append(f"  · `{d['skill']}` → {' + '.join(who) or '查明细'}")
        out += [f"      {x}" for x in d["detail"][:3]]
    return out


@scheduled_job(
    trigger="cron",
    operation="sandbox_skill_drift",
    trading_day_only=False,
    hour=19,
    minute=48,
    misfire_grace_time=1800,
)
def job_sandbox_skill_drift() -> dict[str, Any]:
    """每日 19:48 · 沙箱技能三方核验(与 19:50 两道版本哨兵同一时段).

    ⚠️ 19:48 是刻意的:**排在 20:08 证据包 / 20:30 研判场之前** ——
    此时报出来,重打包与重传都还赶得上当晚的链;链跑完再报 = 只是告诉你
    「今晚那些研判用的是旧方法论」。
    ⚠️ `trading_day_only=False` —— 一个没传上去的 zip 不会因为今天不开盘就自己上去。
    """
    return run_sandbox_skill_drift()


__all__ = ["drift_lines", "job_sandbox_skill_drift", "run_sandbox_skill_drift"]
