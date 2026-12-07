# 生猪期货 LH · 数据覆盖矩阵(MCP vs KB 边界)

> ⚠️ DEC-058 + DEC-054 KB MCP 实时验证 + 铁律 12 实时数据强制 + 工作方式铁律 11 防回归
> **核心用途**:划清"哪些数据写死进 KB(静态)+ 哪些通过 MCP/akshare 真拉(动态)"
> **核心警告**:本文档是**动静态边界契约** · 后续 session 不允许把动态时序写死进 KB(静态过时风险高 · DEC-054 钦定)

---

## 0 · 核心分边界 3 大原则

| 原则 | 核心应用 |
|---|---|
| **静态归 KB** | 周期框架 / 真历史教训 / 定性规律 / 关键时点核心数据快照(年度/季度) |
| **动态归 MCP** | 高频时序(日线/周线/月度)· 实时持仓榜 · 现货周度价 · 母猪存栏月度 |
| **不允许重复** | KB 已存的关键时点 ≠ MCP 拉日线时序 · 各司其职 · 不允许 KB 写死日线 |

---

## 1 · 静态 KB 核心覆盖(本目录 5 文件)

| 文件 | 核心范围 | 数据时效层 | 更新频率 |
|---|---|---|---|
| `profile.md` | 启动前画像 + 产能 4 阶段 + 季节性 + 政策渠道 + 真专业团队 4 家 + 价格历史区间 | 🏛️ L8 历史 + 📅 L4 滚动季度 | 每季度核心校准 |
| `lifecycle.md` | 5 轮完整猪周期复盘(2006-2010 / 2010-2014 / 2014-2018 / 2018-2022 / 2022-当前) | 🏛️ L8 历史 + 📅 L4 滚动 | 每半年核心校准 |
| `triggers.md` | P0/P1/P2 催化剂分类 + 核心观察渠道 | 🏛️ L8 框架 | 政策大变才动 |
| `system-lessons.md` | 散户 5 误区 + 真专业团队差距 5 维度 | 🏛️ L8 永久 | 真新教训触发 |
| `cycle-statistics.md` | 4 轮真周期统计 + 平均规律 + 拐点信号 + PSY 真革命 | 🏛️ L8 历史 + 📅 L4 当前 | 每周期闭环后追加 |

**核心原则**:KB 留**框架 + 关键时点 + 教训** · **不存日线/周线时序**(过时风险高 · MCP 真拉)。

---

## 2 · 动态 MCP 核心覆盖(系统侧 + 用户侧)

### 2.1 已 ship · 核心可用(系统侧 china-invest-futures-market)

| MCP 接口 | 核心功能 | 核心状态 |
|---|---|---|
| `get_futures_main_quotes()` | 全品种期货主力实时行情(含 LH)| ✅ 核心已 ship · 但返回数据真大 · 实用必带 jq 过滤 LH |
| `get_basis_anomaly_check(threshold)` | 基差异常筛选 | ✅ 核心已 ship · LH 基差套利核心辅助 |
| `get_index_futures_basis()` | 股指期货基差 | ⚠️ 不适用 LH(品种边界) |
| `get_treasury_futures()` | 国债期货 | ⚠️ 不适用 LH |
| `health_ping()` | MCP 健康检查 | ✅ 核心已 ship |

### 2.2 已 ship · Phase 2 核心可用(2026-05-07 验测确认)

> 项目说明核心数据 1-7 钦定 · Phase 2 已 ship · 验测真返(部分接口字段定义跟实际真返有 gap · 标核心状态)

| MCP 接口 | 核心功能 | 核心状态(2026-05-07 验测)|
|---|---|---|
| `get_swine_spot_prices(category, days)` | 全国/省级 生猪现货价 N 天时序 | ✅ **核心 ship** · 90 天真返(每日 1 条)· 核心状态最优 |
| `get_hog_inventory()` | description 写"生猪库存 + 母猪存栏" | ⚠️ **真返 LH 仓单**(不是母猪存栏)· description 跟真返 gap · 母猪存栏走 WebSearch + 国家统计局兜底 |
| `get_dce_position_rank(variety, trade_date)` | 大商所 LH 持仓榜 | ⚠️ **当前 timeout**(可能瞬时 · 重试可能恢复)· 走 WebSearch 大商所官网兜底 |
| `get_global_futures_spot(keyword)` | CBOT 玉米/豆粕实时(LH 饲料联动)| ✅ **核心 ship** · 88 品种真返 · 玉米/豆粕真稳定 |
| `get_futures_inventory(variety)` | 期货品种库存 | ⚠️ LH 真返空 · 跟 hog_inventory 重复 · 走 WebSearch 兜底 |
| `get_swine_spot_archive(indicator, days)` | 现货价历史归档(PG)| ⏸️ Phase 3 PG ship 后启用 · 当前走 MCP `get_swine_spot_prices` 直拉 |
| `get_futures_quotes_archive(symbol, days)` | 期货行情历史归档(PG)| ⏸️ Phase 3 PG ship 后启用 |
| `get_futures_news_archive(variety, days)` | 期货新闻历史归档(PG)| ⏸️ Phase 3 PG ship 后启用 · 当前真返空 |
| `get_basis_anomaly_check(threshold, direction)` | 基差异常筛选 | ✅ 核心 ship |
| `mcp__china-invest-usda-nass__get_usda_nass_data` | USDA NASS HOGS 月度 PRICE | ⏸️ 待验测 · 走 WebSearch USDA WASDE 兜底 |

**核心 MCP gap 透明声明**(2026-05-07):
- ⚠️ `get_hog_inventory()` description 写"母猪存栏" 但实际真返 LH 仓单(单位疑似吨)· 核心 gap · 母猪存栏数据**只能走 WebSearch + 国家统计局**
- ⚠️ `get_dce_position_rank('LH')` 当前 2 次 timeout · 走 WebSearch 大商所官网兜底
- ⚠️ Phase 3 PG archive(`*_archive`)接口 Phase 3 ship 前真返空 · 长时序走当前 MCP 直拉

### 2.3 akshare 用户侧核心接口(zwldarren/akshare-one-mcp · Cowork Skills 用)

> C-铁律 2 MCP 双轨制 · 远程 HTTP 走用户侧

| akshare 函数 | 核心功能 | 数据深度 |
|---|---|---|
| `futures_main_sina(symbol="LH0", start_date, end_date)` | LH 主力合约日线 OHLCV(从 2021-01-08)| ⚡ 日级 · 完整时序 |
| `futures_settlement_price_dce(date)` | 大商所结算价(含 LH)| 📅 日级 · 单日全合约 |
| `futures_dce_position_rank(date, vars_list=["LH"])` | LH 大商所持仓榜(前 20 席)| 📅 日级 · 真历史 |
| `futures_hog_warehouse_receipt()` | LH 仓单 | 📅 日级 |
| `spot_hog_soozhu` | 搜猪网 省级生猪现货均价 | ⚡ 实时 |
| `spot_hog_year_trend_soozhu` | 全国出栏均价年度趋势 | 📅 周/月级 |
| `spot_hog_lean_price_soozhu` | 全国瘦肉猪价 | ⚡ 实时 |
| `spot_hog_three_way_soozhu` | 三元仔猪价 | 📅 周级 |
| `spot_hog_crossbred_soozhu` | 二元母猪价 | 📅 周/月级 |
| `futures_pig_info()` / `futures_pig_rank()` | 生猪养殖产业数据中心 | 📅 月级 |
| `macro_china_*`(母猪存栏)| 农业农村部月度数据(待验测)| 📅 月级 |

---

## 3 · 核心硬约束(KB / MCP 都解决不了)

| 硬约束 | 核心现象 | 核心解药 |
|---|---|---|
| **LH 期货历史数据 <2 年**(2021-01-08 上市 · 至 2026-05 才 5.4 年)| 4 个完整猪周期中 LH 期货只覆盖 1.5 个 | KB `lifecycle.md` 加 2010-2017 长周期段(用现货价 + 母猪存栏 20+ 年数据替代)|
| **LLM 训练数据 <2 年**(LH 期货)| LLM 凭感觉答 LH 历史 = 高概率错 | 铁律 12 实时数据强制 · MCP+WebSearch 真拉 |
| **PSY 真革命**(17→24 行业 / 牧原 29-32) | 老规律"母猪 → 价格 12-14 月"传导失灵 · 现 ~10 月 | `cycle-statistics.md` 核心标记 + 每周期校准 |

---

## 4 · 核心数据缺失 3 步铁律(BRIEF v3.1 4.5 段钦定)

LH 分析时 MCP 返空 / WebSearch timeout 必走:

1. **retry 1 次**(可能瞬时失败)
2. 仍空 → **WebSearch 兜底**(铁律 12 实时数据强制 · 关键词:"LH 主力 2026-05 真行情" / "全国生猪现货价 当日核心")
3. 仍找不到 → 标 **L8 训练数据 + 数据缺失透明声明** + **置信度扣 1-2 分**

**❌ 不允许仅标 "待补"**(留尾巴 · 违反 `feedback_no_tail_observe_in_production`)

---

## 5 · 核心动静态分工矩阵(防回归契约)

| 数据类型 | 写死 KB? | 走 MCP/akshare? | 核心理由 |
|---|---|---|---|
| 4 阶段产能框架 | ✅ KB | ❌ | 框架不变 · 静态稳定 |
| 季节性 5 年规律 | ✅ KB | ❌ | 核心教训 · 静态稳定 |
| LH 日线 OHLCV | ❌ | ✅ MCP | 每日变 · 写死必过时 |
| 母猪存栏月度时序 | ❌ | ✅ MCP | 每月更新 · 写死必过时 |
| 现货价高频时序 | ❌ | ✅ MCP | 每日/每周变 · 写死必过时 |
| 历史关键时点核心数据(年度高低 + 母猪存栏快照)| ✅ KB | ❌ | 教训型 · 静态稳定 |
| 4 轮周期统计真规律 | ✅ KB | ❌ | 核心规律 · 静态稳定 |
| 真专业团队方法论 | ✅ KB | ❌ | 核心教训 · 静态稳定 |
| 散户 5 误区 | ✅ KB | ❌ | 核心风险提示 · 静态永久 |
| 持仓榜变迁(席位移动)| ❌ | ✅ MCP | 每日变 · 走 MCP `get_dce_position_rank` |
| 当前周期位置判断 | ⚠️ KB 留快照 + MCP 核心校准 | ✅ MCP 真验证 | DEC-054 钦定 KB 必先 MCP 实时验证 |

---

## 6 · 后续 session 核心引用规则(防回归)

任何后续 session 写 / 改 LH 相关 KB 文件前必须:

1. **先读本文档** · 确认动静态分工
2. **不允许把 MCP 该拉的时序写死进 KB**(违反 = 用户直接打回 · 铁律 11 防回归)
3. **不允许把 KB 该留的核心教训删掉省篇幅**(违反 = 凭感觉砍 · 铁律 11 防回归)
4. 核心数据缺失走 3 步铁律(MCP retry → WebSearch → 标 L8 + 透明声明)

---

## 7 · 跟其他 KB / Skill 关系

- `livestock_pig/profile.md` · 启动画像 + 产能 4 阶段
- `livestock_pig/lifecycle.md` · 5 轮周期复盘(含 2010-2017 长周期段)
- `livestock_pig/triggers.md` · P0/P1/P2 催化剂
- `livestock_pig/system-lessons.md` · 散户 5 误区
- `livestock_pig/cycle-statistics.md` · 核心统计 + PSY 真革命
- `skill-104-commodity-11d` · 11 维度科学框架
- `skill-105-livestock-track` · 生猪 6 阶段周期判断
- `skill-106-position-rank-decode` · 大商所持仓榜解读

---

## 核心版本

- **v1.1**(2026-05-07 22:50)· MCP Phase 2 验测后核心校正 · §2.2 从"待 ship"改"已 ship 核心可用"+ 核心 gap 透明声明(`get_hog_inventory` description 跟真返 gap · `get_dce_position_rank` timeout · `get_futures_inventory` 真返空)
- v1.0(2026-05-07)· 首版 · DEC-058 钦定 · 用户 "按你最优理解执行" 触发

<!-- MARK:6k-commodity-futures-2026-09-06 -->
## 2026-09-06 核(DEC-218 第 6k 批 · 消费方标记 · §2 MCP 实况更新)

- **消费方**:`commodity-futures-comprehensive`(SKILL.md 数据面实况表 · skill-105 数据面段)。动静态边界(§0 / §5)不变。
- **§2.1 / §2.2 实况(2026-09-05 逐个真调)**:`get_swine_spot_prices` ✅ · `get_swine_spot_archive` ✅(PG `swine_spot_archive` 2026-05-08 起 · soozhu / soozhu_year 两口径)· `get_futures_main_quotes('LH0', days)` ✅(新语义:传主连代码返日线 · 留空返目录)· `query_futures_daily('LH0')` ✅(PG 2025-01-02 起)· `query_futures_basis('LH')` ✅(PG 2026-03-19 起)· `get_global_futures_spot` ✅ · `get_basis_anomaly_check` ✅(默认 2% 阈值会把半数品种判异常 · 现货静态率 24.9%);**仍坏 / 空**:`get_dce_position_rank('LH')` BadZipFile(归档 `futures_position_rank_archive` 大商所 0 行 · 仅 SHFE / CZCE)· `get_position_rank_sum` 同错 · `get_hog_inventory` 返 LH 仓单(描述反向)· `get_futures_inventory('LH')` 空 · `get_futures_quotes_archive('LH0')` 空(5 分钟归档停更)· `get_futures_news_archive('LH')` 空(央视归档不按品种)· `get_cftc_cot('corn')` 返外汇 COT。
- **§2.3「macro_china_*(母猪存栏)待验测」**:系统侧 `hog_inventory_monthly`(`query_hog_inventory`)灌的是 akshare `futures_hog_supply()` 默认项 = 玄田「猪肉批发价」(元/kg · 日度 · 2026-02-08 起 · `sow_inventory_10k` 全空),**不是存栏**;能繁母猪仍只能联网(国家统计局季度 / 农业农村部月度)。
- **§3「PSY 真革命 · 现 ~10 月」**:保留;红线按 3,750(2026-05-14)。
- **§4 / §6 的「三步铁律 · 置信度扣分 · 不允许…」**:任务纪律住 spec 与 `AGENT_IDENTITY`,本文只保留数据边界。
