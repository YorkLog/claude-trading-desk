"""通用工具模块(B0-11+ 持续扩展)

⚠️ 模块级原则:
- 每个工具单文件单职责(对齐 src/core 范式)
- 不引入新重型依赖(红线 1)
- 跟 src/core 区别:core = 跨域基础设施(circuit_breaker 等)·
  utils = 业务相关工具
- 🪦 `anti_lazy_parser.py`(反偷懒五件套解析 · B0-11)2026-10-29 删:它按「理由条数 · 训练数据占比 <10%」数量格判,
  已随 DEC-287 E-2(五件套改内容门)退役;唯一调用路是 `feishu.dispatch.send_card(enable_anti_lazy=True)`,全仓零调用方传过 True。
  五件套现在只在写口判(`record_decision` 闸门 1)—— 别从 git 历史捡回来接卡片面。
"""

from __future__ import annotations
