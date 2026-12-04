# 商品周期 KB · commodity-cycles/

> ⭐⭐⭐ **C-铁律 5 钦定纯数据型 KB**(2026-04-28)· 永久无 EMBA / your-philosophy
> **DEC-058 钦定**(2026-05-07)· KB 第 5 类 · 商品期货周期专门
> **DEC-054 KB MCP 实时验证铁律**:LLM 引用 profile/lifecycle/triggers 字段写决策建议前必先调 MCP 真验证

## 范围

商品期货品种深度周期 KB · 跟 `tenbagger-genesis/` 同款 4 文件结构(profile / lifecycle / triggers / system-lessons)。

## 已 ship 实例

| 品种 | 合约 | 上市 | 路径 |
|---|---|---|---|
| 生猪 | LH 大商所 | 2021-01-08 | `livestock_pig/` |

## 后续可复制范式做

豆粕 / 玉米 / 铜 / 铁矿 / 原油 等(暂不做 · 看用户真需求触发)

## 数据来源核心

- **AKShare 已有 12+ 接口**(`futures_hog_*` / `spot_hog_*` / `futures_dce_position_rank` / `futures_inventory_em` 等)
- **USDA NASS Quick Stats**(美农产品国际联动 · 免费 + API key)
- **EIA Open Data**(能源期货国际联动 · 完全免费)
- **中央气象台 / NOAA**(极端天气 · WebSearch 兜底)
- **农业农村部 / 涌益咨询 / 卓创资讯**(中国行业数据 · 通过 akshare 聚合)
- **WebSearch**(铁律 12 实时数据强制 · 政策/疫病/突发兜底)

## 4 文件结构(每个品种必备)

| 文件 | 内容 |
|---|---|
| `profile.md` | 产能阶段 / 季节性曲线 / 政策渠道 / 主要养殖/生产企业 / 主要期货合约 |
| `lifecycle.md` | 历史周期复盘(关键周期 + 拐点案例) |
| `triggers.md` | 催化剂优先级 P0-P2 |
| `system-lessons.md` | 散户常见误区 + 真专业团队 vs 散户差距 |

详见 RFC `docs/rfcs/2026-05-07-commodity-futures-extension.md` + DEC-058。

<!-- MARK:6k-commodity-futures-2026-09-06 -->
## 2026-09-06 核(DEC-218 第 6k 批 · 消费方标记)

- **消费方**:`commodity-futures-comprehensive`(唯一);目录里仍只有 `livestock_pig/` 一个品种(六份 · 2026-09-06 各带核段),「后续可复制范式(豆粕 / 玉米 / 铜 …)」未做;skill-104 引的 `commodity-cycles/<品种>/profile.md`(非生猪)与 `industries/<commodity>/fundamentals.md` 不存在。
- **数据来源表**:AKShare 接口已由系统侧 MCP `futures-market`(19 工具)封装,实况见 `livestock_pig/data-coverage.md` 2026-09-06 核段(大商所持仓榜 BadZipFile · 仓单 / 猪肉批发价两处误标 · 三个归档读口空);USDA NASS / EIA 需 API key。
- **末行引的 RFC** `docs/rfcs/2026-05-07-commodity-futures-extension.md` 不存在(`docs/rfcs/` 只剩两份 2026-04-24 件);DEC-058 是唯一依据。
