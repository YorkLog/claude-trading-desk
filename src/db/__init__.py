"""PG 访问层 · A-3 起(DEC-010 / DEC-012 / Round 2 E4)

子模块:
- migrations  · Alembic · 14 表(其中 12 张在 PG,2 张在 SQLite)· 0001-0005
- pool        · 连接池 + DEC-010 隔离级别装饰器(A-3 工作项 4)
- health      · 每分钟 ping PG(A-3 工作项 6 · Round 2 E4)
- holdings    · B-3 第 1 批 持仓表访问层(Hook_5/20/37/21 数据源)
- candidate_pool · B-3 第 1 批 候选池访问层(Hook_38 数据源)· b3-batch3 加 'user_self' source
- traders     · B-3 第 2 批 游资 55 画像访问层(MCP 6 工具背后 + Skill 11/38/61 间接调用)
- _traders_seed_data · B-3 第 2 批 55 画像 seed 数据子包(top1/tier1/institution · 决策 9 钦定)
- stocks      · B-3 第 3 批 全 A 股元数据 helper(seed_stocks_basic + ensure_exists FK 前置)
- daily_quotes · B-3 第 3 批 日线 helper(T+N 回填 + Hook_14 连续弱势数据源)
- actions     · B-3 第 3 批 LHB 90 天 backfill 表(MCP query_actions_by_scenario 真数据源)
- decisions   · B-3 第 3 批 决策档案表(L-A9-08 解 Hook_10 + DEC-046 D8.4 历史决策对照)
- json_dumps  · 进程级 json / jsonb 序列化(Decimal / 日期不硬崩 · 台账 #1122)—— 本包导入时即装
"""

from src.db.json_dumps import install_json_dumps as _install_json_dumps

# 🔴 台账 #1122:凡导入 src.db 的进程(连接池 / MCP 直连 / 脚本建连都经这里)写 json / jsonb 走同一个 dumps
_install_json_dumps()
