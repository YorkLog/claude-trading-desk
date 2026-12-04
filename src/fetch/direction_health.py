"""🪦 方向健康度作业已退场(W5j · 2026-11-23 · 重大修复「夜里不再出买单」)· 本模块只剩这段墓碑.

原作业 `direction_health`(交易日 18:20 · DEC-158 C5 · 0 LLM)到 2026-10-18(审计 D-1)只剩一项:⓪ active 方向
`key_stocks` 为空 / `weight` 为 NULL ⇒ 告警卡 + 该方向 key_stocks 上**买入侧** executable 腿 `confirm` 留痕
(`exec_flagged_direction:<日>` 卡);另写 `var/outputs/direction_health.json` 给盘中到价扫描机械核对第④项读。

为什么退:
- 设计稿 `docs/audits/DESIGN-2026-11-18-desk-trader-night-prep.md` §16.3 第 1 条把本文件列为死件(「只剩一条完整性检查 ·
  并入对象体检」· 第 1425 行);
- 它的留痕与告警只对夜里武装的 executable 买腿有意义,重大修复起夜里不再武装买入腿(W0-SPEC §6.1 `night.buy_leg`)。

功能迁移清单(铁律 31 v5 · 详 `docs/audits/major-fix/receipts/W5j-receipt.md`):
| 原功能 | 去向 |
|---|---|
| ⓪ 方向结构缺失告警 | 孤儿 · 设计稿写「并入对象体检」,对象体检(W9)尚无此项 ⇒ 回执登「没人接」交主会话 |
| 买入侧 executable 腿留痕 + `exec_flagged_direction` 卡 | 有意废止(对象没了) |
| `direction_health.json` | 停写(最后一版留在盘上);到价扫描第④项只对带 `mechanical_checks.direction_key` 的 executable 腿有意义 —— 卖出侧写方(kill / 保护 / 浮盈 / 隔夜 / 出场结构)不写这个键 ⇒ 卖出腿判 `skip` 不变;executable 买腿已不进扫描面(W5j 第 5 组) |

模块文件保留是因为 `scripts/scheduler/main.py` 按模块名 import 注册作业(W5j 禁碰 `scripts/**`)—— 集成时由主会话删那一行与本文件。
"""

from __future__ import annotations
