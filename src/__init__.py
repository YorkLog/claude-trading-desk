"""china-invest · 核心代码包根(plan v2.2.3)"""

# ══ 🔴 stdout 强制 UTF-8(DEC-204 补 · 2026-08-30 · 治「一整类」不是「一处」)══════════
#
# ## 病
# Windows 控制台默认 GBK。**全仓 54 份 scripts 会往 stdout 打 emoji**,其中 31 份此前裸奔:
# `UnicodeEncodeError` 崩在**第一句 print** ⇒ 一个字结果都看不到。
# `audit_ifind_field_mapping.py` / `audit_spec_dead_refs.py` / `verify_skill_pack_integrity.py`
# 三份还在「开工前八条现查」名单里 —— 忘了带 `PYTHONIOENCODING=utf-8` 就等于那三条没跑。
#
# ## 🔑 为什么它特别毒
# **它只在有输出的时候炸。** 一个「永远没发现问题」的检查器反而永远不崩 ⇒
# **越是在报真问题的时候越会哑掉**,而哑掉的样子(退出码非 0、无输出)跟环境问题一模一样。
#
# ## 为什么放这里而不是逐个删 emoji
# 逐个删是「修 31 处」,下一份新脚本照样踩(铁律 43.2:高频+低注意力+零机器面 ⇒ 漏是必然)。
# 放在包根 = **任何 `import src.*` 的入口自动获得**,零记忆成本。
# 不 import src 的 4 份脚本各自显式调 `ensure_utf8_stdout()`,
# 并由 `tests/unit/test_stdout_utf8_class_guard.py` 机械守住不许再出现第 5 份。
#
# ⚠️ **只改 encoding 不设 errors** —— 设 `errors='replace'` 会把编不出的字符**静默**换成 `?`,
#    那是用「看起来正常」换「崩」,比崩更坏(读的人不会怀疑它)。
# ⚠️ MCP stdio server 也走这条:JSON-RPC 本就规定 UTF-8,GBK 才是 bug。
#    import 时 stdout 尚未写过任何字节 ⇒ 无缓冲丢失风险。


def ensure_utf8_stdout() -> None:
    """把 stdout/stderr 切成 UTF-8 · 幂等 · 任何失败都静默跳过(它不该拖垮任何程序)。"""
    import sys

    for stream in (sys.stdout, sys.stderr):
        try:
            if getattr(stream, "encoding", "").lower().replace("-", "") == "utf8":
                continue
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001 · 非 TextIO / 已关闭 / 被重定向 → 保持原样
            pass


ensure_utf8_stdout()
