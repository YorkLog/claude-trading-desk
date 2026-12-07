"""快讯 `matched_codes` 的「主体 / 被提及」判定 · 纯函数(AUDIT-2026-09-16 N1 · `pending_work #647`)

## 它治的病(2026-09-15 哨兵卡一实证)

财联社快讯 2963523《森合高科:公司产品已进入中国黄金、招金集团、紫金矿业、山东黄金等国内龙头矿企供应链》
的 `matched_codes = [XXXXXX, XXXXXX, XXXXXX]` —— 抽码本身是对的(`extract_codes_by_name`
按首次出现位置排序,标题股在前)。错在**渲染**:夜链增量包 / 隔夜扫描 / 哨兵预核只印命中「观察集」
的码(`[XXXXXX]`),不印那只票自己的名字、不分它是这条快讯的**主体**还是**被提及的客户** ⇒
哨兵据此写成「XXXXXX 森合高科 · 产品已进入…供应链(armed 腿 #1641)」—— XXXXXX 是山东黄金,
那条腿也是山东黄金的。任何快讯只要把观察集里的公司当客户 / 同行 / 对手提一句,就会以那家公司的码
配上快讯主体的名字进卡。

## 判据(只此一份 · 三个渲染方都转调)

- **主体** = 名字出现在**标题**里的那些码;标题里一个都没有 ⇒ 退回 `matched_codes[0]`
  (抽码器按首次出现位置排序,第一位就是最先被点名的那家)。
- 其余一律 **提及**。
- 🔴 **外媒行**(DEC-230 §6.23):英文标题里不会有中文名 ⇒ 调用方传 `en_title_codes`
  (`news_entities.foreign_title_codes` · 标题里英文名点到的票);此时主体 = 其中的码,
  **不做「退回第一个码」的兜底** —— 外媒正文常以「according to Caitong Securities」引用券商,
  兜底会把被引用方当成报道主体。
- 渲染 `XXXXXX 山东黄金(提及 · 主体 XXXXXX 森合高科)` / `XXXXXX 森合高科(主体)`;
  名字取不到时印码不印名(**不猜名** · 闸门 12 对偶)。

⚠️ 它只判「这条快讯说的是不是这只票」,不判利好利空(那是 `news_attribution` 与关键词面的事)。
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

__all__ = ["classify_roles", "render_code_tag", "role_suffix", "subject_codes", "title_head"]

SUBJECT = "subject"
MENTION = "mention"


_HEAD_TERMINATORS = ("：", ":", "｜", "|", " —", "—")


def title_head(title: str) -> str:
    """标题主语段:去掉开头「【」,截到第一个冒号 / 竖线 / 破折号;没有分隔符 ⇒ 整句就是主语段."""
    t = (title or "").strip().lstrip("【").strip()
    cut = len(t)
    for sep in _HEAD_TERMINATORS:
        i = t.find(sep)
        if 0 < i < cut:
            cut = i
    return t[:cut].strip()


def subject_codes(
    matched_codes: list[str],
    *,
    title: str,
    names: dict[str, str],
    en_title_codes: Collection[str] | None = None,
) -> list[str]:
    """返回主体码列表:名字出现在标题**主语段**里的;一个都没有 ⇒ `[matched_codes[0]]`;空入参 ⇒ `[]`.

    `en_title_codes` 非 None = 外媒行:主体 = 其中的码(无兜底)。
    """
    codes = [str(c) for c in (matched_codes or []) if c]
    if not codes:
        return []
    if en_title_codes is not None:
        return [c for c in codes if c in en_title_codes]
    head = title_head(title)
    hits = [c for c in codes if names.get(c) and names[c] in head]
    return hits or [codes[0]]


def classify_roles(
    matched_codes: list[str],
    *,
    title: str,
    names: dict[str, str],
    en_title_codes: Collection[str] | None = None,
) -> dict[str, str]:
    """{code: 'subject' | 'mention'} · 只对 `matched_codes` 里的码出结论."""
    subs = set(
        subject_codes(matched_codes, title=title, names=names, en_title_codes=en_title_codes)
    )
    return {str(c): (SUBJECT if str(c) in subs else MENTION) for c in (matched_codes or []) if c}


def _name_of(code: str, names: dict[str, str]) -> str:
    n = names.get(code)
    return f"{code} {n}" if n else code


def role_suffix(
    code: str,
    matched_codes: list[str],
    *,
    title: str,
    names: dict[str, str],
    en_title_codes: Collection[str] | None = None,
) -> str:
    """给「某码 + 这条快讯」出括号后缀:`(主体)` / `(提及 · 主体 XXXXXX 森合高科)`.

    码不在 `matched_codes` 里(调用方过滤错了)⇒ 返空串,不硬凑。外媒行正文里没有主体 ⇒ `(提及)`。
    """
    roles = classify_roles(matched_codes, title=title, names=names, en_title_codes=en_title_codes)
    role = roles.get(str(code))
    if role is None:
        return ""
    if role == SUBJECT:
        return "(主体)"
    subs = [c for c, r in roles.items() if r == SUBJECT]
    if not subs:
        return "(提及)"
    return "(提及 · 主体 " + " / ".join(_name_of(c, names) for c in subs) + ")"


def render_code_tag(
    code: str,
    matched_codes: list[str],
    *,
    title: str,
    names: dict[str, str],
    en_title_codes: Collection[str] | None = None,
) -> str:
    """`XXXXXX 山东黄金(提及 · 主体 XXXXXX 森合高科)` —— 码 + 真名 + 角色后缀,一处渲染."""
    return _name_of(str(code), names) + role_suffix(
        str(code), matched_codes, title=title, names=names, en_title_codes=en_title_codes
    )


def load_names(conn: Any, codes: list[str]) -> dict[str, str]:
    """`stocks.name` 批量取名(闸门 12 对偶 · 不凭印象)· 失败返空 dict(渲染退回只印码)."""
    want = sorted({str(c) for c in codes if c})
    if not want:
        return {}
    try:
        with conn.execute("SELECT code, name FROM stocks WHERE code = ANY(%s)", (want,)) as cur:
            rows = cur.fetchall()
        out: dict[str, str] = {}
        for r in rows:
            code = str(r["code"] if isinstance(r, dict) else r[0])
            name = r["name"] if isinstance(r, dict) else r[1]
            if name:
                out[code] = str(name)
        return out
    except Exception:  # noqa: BLE001 · 取名失败只影响渲染(印码不印名),不阻断打包
        return {}
