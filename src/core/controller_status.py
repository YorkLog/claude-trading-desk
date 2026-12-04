"""实控人三态的派生规则(PLAN 1.14 · DEC-210 · 审计 L5 F-05)

## 病

`actual_controller_snapshot.controller_status` 是 DEC-204 建的**三态**:
`known`(有实控人)/ `none`(供应商确认无实控人 · 双向真信号)/ NULL(未核验)。

写口只写得出其中**一态**:`_mark_confirmed_empty` 写 `none`,而 `known` 从来只在
migration 0191 里按 `name` 非空回填过一次 —— yaml 的 `indicator_map` 里没有任何东西写它。
于是每次月初 slot3 全量重写快照行,`name` 有值而 `controller_status` 落 NULL,
**上个月回填的 known 被洗掉**。

现查 2026-09-01:`no_actual_controller` 旗 **5,131 / 5,572 = 92% 返 no_data**;
`actual_controller_snapshot` 最新行 `controller_status` NULL 而 `name` 非空 **5,109 行**;
其中 **5,101 个 code「最新行 NULL 但历史行 known」**。DEC-204 上线两天即失明。

## 治

**一条规则,两处引用**(写口派生 + 读口兜底),不许各写一遍:

> `name` 非空 ⇒ `known`(有名有姓的实控人就是「有实控人」)

写口(`ifind_supplement._upsert_rows`)在落库时派生,治**将来**;
读口(`redflag_daily._flag_no_actual_controller`)对历史 NULL 行同样派生,治**现在**
—— 只改写口的话,这面旗要等到下一次月初 slot3 才恢复视力。

⚠️ 派生**只上升不下降**:`name` 为空**不**推出 `none`(那是「没取到」还是「真没有」
分不出来的那一半,只有供应商明确返空才写 `none` —— 这正是 DEC-204 建这个三态的理由)。
"""

from __future__ import annotations

__all__ = ["STATUS_KNOWN", "STATUS_NONE", "derive_controller_status"]

STATUS_KNOWN = "known"
STATUS_NONE = "none"


def derive_controller_status(status: str | None, name: str | None) -> str | None:
    """按已有状态与实控人名派生三态· 返 None = 仍然未核验(**不猜**)。

    - 已有非空状态 ⇒ 原样保留(供应商确认的 `none` 永远不被名字覆盖)
    - 状态空 ∧ `name` 非空 ⇒ `known`
    - 两者都空 ⇒ None
    """
    if status is not None and str(status).strip():
        return str(status).strip()
    if name is not None and str(name).strip():
        return STATUS_KNOWN
    return None
