"""小样本线 · 单一真相(2026-10-07 · DEC-272 §2 同批缺陷修复 · 量尺体检 #7).

## 治什么

同一句「样本不足 · 只报方向」此前在四处各写一个数:代码 `winrate_strata.MIN_SAMPLE`(n_eff < 5)·
技能文本「matured_n < 10 只入附注」· 周会仪表盘「n < 20 只报方向」· MCP description「< 40 标 informational」
⇒ 同一格读数在代码里够格、在卡面上不够格、在技能里又够格,读的人按哪一处念都可能是错的。

## 口径

**有效独立样本数 n_eff < `SMALL_SAMPLE_N_EFF` ⇒ 「样本不足 · 只报方向」**:照印读数与 n,不念幅度 / 倍数 / 胜率高低,
不据它下结论。读方手里只有名义 n(没有 n_eff)时拿名义 n 比同一条线 —— 名义 n ≥ n_eff,那是偏宽松的一侧,
印出时注明「名义 n」。

⚠️ 不管这条线的:由**检出力**推出来的门(如出场质量 `EXIT_QUALITY_MIN_NEW_CYCLES = 20` 来自 MDE 5.6pp)
是另一件事 —— 它问「这么多样本能不能分出目标差」,不是「样本少到只能看方向」,各自留在原处。

判据五件(铁律 50 · 登记 `constant_registry` 键 `sample_size.SMALL_SAMPLE_N_EFF`):
① 定义 = 上句 ② 口径 = 有效独立样本(同日同簇折减 · `src/analytics/sample_uniqueness`)· 无 n_eff 时名义 n
③ 初值来源 = DEC-272 §2 同批缺陷修复:原四处 5 / 10 / 20 / 40 各写一个数 ⇒ 统一取技能文本已在用的 10(不是单独拍板的数)
④ 修正触发 = 周会分层读数里 n_eff 在 [10, 20) 的格,其方向在下一次快照翻转的比例 > 1/3 ⇒ 线偏低,复审
⑤ 变更日志 = `constant_registry`。
"""

from __future__ import annotations

#: 有效独立样本数低于此 ⇒ 「样本不足 · 只报方向」(全仓唯一一处 · 读方一律引用,不另写数)
SMALL_SAMPLE_N_EFF = 10

#: 卡面 / 周会印给人看的那句话(与常量同住,改线时文案跟着变)
SMALL_SAMPLE_LABEL = f"n_eff<{SMALL_SAMPLE_N_EFF} 样本不足 · 只报方向"


def is_small_sample(n_eff: float | None, n: int | None = None) -> bool:
    """n_eff 有值按 n_eff 判;没有就按名义 n 判(偏宽松一侧);两者都没有 ⇒ 视为不足."""
    if n_eff is not None:
        return float(n_eff) < SMALL_SAMPLE_N_EFF
    if n is not None:
        return int(n) < SMALL_SAMPLE_N_EFF
    return True


__all__ = ["SMALL_SAMPLE_LABEL", "SMALL_SAMPLE_N_EFF", "is_small_sample"]
