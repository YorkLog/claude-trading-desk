"""产业链图谱(industry-supply-chain)chain.md 结构校验器(DEC-109 Phase 1d · 2026-06-02).

模块定位:
- 链图是**定性研究**(KB markdown · LLM Read · Cowork digestion 填充 · 非 Python 调 LLM 红线 7/8)
- 本模块**只校验结构**(必需段 / link_role 合法 / mainline_key 锚定 / Citations 段存在)·
  **不判内容真实性**(真实性是 Cowork digestion 的铁律 12 责任 · 真研究带 citations)
- 用途:① Phase 1d 真测(模板/seed 结构 parity)② digestion task 填完自检(require_digested)
  ③ Phase 7 终审 + CI 守护:残缺/无 citation 链图进不了读路径

降级诚实(L6 类比):结构残缺 → assert_valid_chain_graph 抛 ChainGraphError(不裸 pass 伪造"合规")。

link_role 词表**单一真相** = src/db/active_directions.LINK_ROLE_VALUES(import 不复制 · 防漂移)。

⚠️ DEC-109 Phase 1d 钦定(2026-06-02 · 用户拍板 ship 轻量 validator)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-109-v9-comprehensive-upgrade-blueprint-2026-06-02.md
"""

from __future__ import annotations

import re
from pathlib import Path

from src.db.active_directions import LINK_ROLE_VALUES

# 链图 KB 根(相对项目根 · 沙箱 C:/trading-desk 挂载 · 消费方 LLM Read 此相对路径)
CHAIN_GRAPH_ROOT = "knowledge-base/industry-supply-chain"
TEMPLATE_FILENAME = "_TEMPLATE_chain.md"
CHAIN_FILENAME = "chain.md"

# digestion 未填充占位哨兵(模板/seed 用 · Cowork 填真内容时删 · 铁律 12)
PENDING_SENTINEL = "待 Cowork digestion 填充"

# 必需结构段(## 标题含此关键词 · 缺 = 结构残缺 error)
_REQUIRED_SECTIONS: tuple[str, ...] = ("链结构", "Citations")

# mainline_key 锚定头 <!-- mainline_key: <key> --> · 锚 active_directions.direction_key
_MAINLINE_KEY_RE = re.compile(r"<!--\s*mainline_key:\s*([a-z0-9_]+)", re.IGNORECASE)
# link_role 标注(link_role: <role> · 占位 <...> 首字符非字母不匹配)
# IGNORECASE 容大小写 label + 捕大写值(→ 严格 case 校验 flag 'Leader');[a-z_0-9] 捕全 token(catch 'upstream2' typo)
_LINK_ROLE_RE = re.compile(r"link_role:\s*([a-z_0-9]+)", re.IGNORECASE)


class ChainGraphError(ValueError):
    """链图结构非法(L6 诚实抛 · 不裸 pass)."""


def extract_mainline_key(content: str) -> str | None:
    """抽 mainline_key 锚定头(锚 active_directions.direction_key)· 无返 None."""
    m = _MAINLINE_KEY_RE.search(content)
    return m.group(1) if m else None


def is_pending_digestion(content: str) -> bool:
    """含占位哨兵 = 尚未 Cowork digestion 填充(结构可合规但内容待填)."""
    return PENDING_SENTINEL in content


def validate_chain_graph(content: str, *, expected_key: str | None = None) -> list[str]:
    """结构校验 · 返 issue 列表(空 = 结构合规)· **不判内容真实性**.

    检查:
    1. mainline_key 锚定头存在(+ 若传 expected_key 则匹配 · 锚 active_directions.direction_key)
    2. 必需 ## 段齐(链结构 + Citations)
    3. 所有 link_role ∈ LINK_ROLE_VALUES(写入端桥词表一致 · 防漂移)
    """
    issues: list[str] = []

    key = extract_mainline_key(content)
    if key is None:
        issues.append("缺 <!-- mainline_key: <key> --> 锚定头(锚 active_directions.direction_key)")
    elif expected_key is not None and key != expected_key:
        issues.append(f"mainline_key={key!r} 与目录/期望 {expected_key!r} 不锚定")

    for section in _REQUIRED_SECTIONS:
        if section not in content:
            issues.append(f"缺必需段(## 标题含 '{section}')")

    for role in _LINK_ROLE_RE.findall(content):
        # 严格小写规范(不 .lower())· 与 DB 写入端 _validate_key_stocks_link_roles 一致
        # 防 'Leader'(validator 过但 DB 拒)+ 'upstream2'(typo)漂入读路径
        if role not in LINK_ROLE_VALUES:
            issues.append(f"link_role={role!r} 不 ∈ {LINK_ROLE_VALUES}")

    return issues


def assert_valid_chain_graph(
    content: str, *, expected_key: str | None = None, require_digested: bool = False
) -> None:
    """结构非法 → 抛 ChainGraphError(L6 不裸 pass).

    require_digested=True(digestion 填完自检):含占位哨兵也抛(铁律 12 须真内容)。
    """
    issues = validate_chain_graph(content, expected_key=expected_key)
    if require_digested and is_pending_digestion(content):
        issues.append(f"含占位哨兵 {PENDING_SENTINEL!r}(require_digested · 须真研究内容 · 铁律 12)")
    if issues:
        raise ChainGraphError("链图结构非法:" + " · ".join(issues))


def iter_chain_graph_files(project_root: Path) -> list[Path]:
    """枚举已建链图 <key>/chain.md(排除模板/README)· Phase 7 终审 + CI 守护用."""
    root = project_root / CHAIN_GRAPH_ROOT
    if not root.is_dir():
        return []
    return sorted(p for p in root.glob(f"*/{CHAIN_FILENAME}") if p.is_file())


__all__ = [
    "CHAIN_FILENAME",
    "CHAIN_GRAPH_ROOT",
    "PENDING_SENTINEL",
    "TEMPLATE_FILENAME",
    "ChainGraphError",
    "assert_valid_chain_graph",
    "extract_mainline_key",
    "is_pending_digestion",
    "iter_chain_graph_files",
    "validate_chain_graph",
]
