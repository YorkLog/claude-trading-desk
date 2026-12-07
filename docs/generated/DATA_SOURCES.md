# 数据源清单(生成件 · 勿手改)

> `scripts/gen_data_sources.py` 生成 · 2026-12-06T21:08:50+11:00
> 🔴 **DEC-230(2026-09-17)iFinD 单一主源**:fallback 链路由与 AKShare / BaoStock / mootdx / Tushare 适配器已删;tushare 只在 yaml 标 `emergency_only` 的表上供手动应急;免费源只剩期货 / 新闻类(拍板保留)与周一待换源的残留(见第 2 节)。

## 1 · yaml 补数链 × 目标表(`ifind_supplement` / `tushare_supplement`)

> 这两条 yaml 驱动的补数链写着系统里相当一部分日频落表;`tushare` 标 `emergency_only` / `retired` 的表不算日常写方。

**双写表(0 张)** —— 两条链写同一张表 ⇒ **主键必须装得下两家**,否则谁最后跑谁赢,而「谁最后」由两个 cron 的相对时刻决定。实证:`ifind_individual_capital_flow_daily` 主键原为 `(code, trade_date)`,2026-09-07 起 tushare 的 21:30 晚间兜底班排到 iFinD 19:30 之后,**把 6,291 行付费主源整片盖掉,连续两天零告警**(migration 0237 已把 `source_vendor` 补进主键)。

| 目标表 | 写方 | 主键装得下两家吗 |
|---|---|---|

单写表 43 张(略)· 判据面见 `tests/unit/fetch/test_capflow_vendor_pk_0237.py`

**tushare 手动应急表**(3 张 · `python -m src.fetch.tushare_supplement --emergency <表>`)—— 只在 iFinD 写方断流时手动跑,恢复后必须按各写方注释用 iFinD 覆盖回去:

- `daily_basic_daily` · 认证列 13:`close, turnover_rate, turnover_rate_f, volume_ratio, pe, pe_ttm, pb, ps, total_share, float_share, free_share, total_mv_yi, circ_mv_yi`
- `margin_detail_daily` · 认证列 8:`rzye, rqye, rzmre, rqyl, rzche, rqchl, rqmcl, rzrqye`
- `stk_limit_daily` · 认证列 2:`up_limit, down_limit`

> 认证列清单的单一真相 = `config/data_dictionary.yaml` `tables.<表>.emergency.columns`(W8 · DEC-250 · 2026-09-26 从 yaml `emergency_columns` 搬入);`daily_quotes` 的备源补缺(W4 · DEC-245 §6)写方自带映射,字典登记同一份列供核对。

## 1b · 实时口单出口(W8 · DEC-250)· MCP server 直连 iFinD 的引用

> 口径:`src/mcp_servers/*.py` 里引用 `src.fetch.ifind_*` / `ifind_*.` 的**代码行数**(不含 `ifind_realtime` 单出口 · 不含注释行)。目标是按 `ifind_realtime` 样板收口,**每次动到那个 server 时顺手收**(PLAN §2.A W8 · 不专门开工)。现值 **19** 行 · 期望方向:下降。

| server | 直连行数 |
|---|---:|
| `china_market` | 8 |
| `hk_market` | 3 |
| `china_market_dec056` | 2 |
| `level2_book` | 2 |
| `block_trade` | 1 |
| `query_intraday` | 1 |
| `shareholder` | 1 |
| `us_market` | 1 |

## 2 · 仍调免费源 akshare 的 job(`src/fetch/intel_jobs.py` · 4 个)

> 🔴 调用点写在函数体里(含经 `_run_*` 这类 helper 的**间接**调用),任何模块级清单都看不见⇒ 本节按 AST 扫调用点(2026-09-10 首版曾报 `0 条 = 假绿`;2026-09-17 补认间接调用,质押两个 job 此前漏网)。
> 🔑 `_safe_akshare_call` 是**单源**包装(DEC-230 起没有备用后端参数)⇒ **凡调它的 job,取数源必然是免费源**;只剩「付费源是不是先调、免费源只是应急或补列」一个问题。

**A · 化石链序**(0 个)—— 免费源在头,而**付费源就在同一个函数里兜底** ⇒ 反爬时先把免费源重试穿(实测 em 6 次 × 120s = 单轮 12 分钟)才轮到付费主源。按 `DEC-230`(iFinD 唯一主源 · 一类数据一个源)这个形态本身就不该存在。

- (无)

**B · 免费源单写**(2 个)—— 没有付费头源,整张表由免费源写 ⇒ 按 `DEC-230` 要么换 iFinD 单写、要么有拍板豁免(处置列写明是哪一种)。⚠️ 判(略)**必须带一次真调证据**,「声明式的做不到」只说明没试过。

- `job_fetch_share_pledge_retry` · **keep_by_ruling** —— DEC-230 §9 补记(2026-09-23 用户拍板):质押 / 增减持 / 南向等交易所与公司披露的事实各源一致,不为口径统一换 iFinD ⇒ 现源保留(原「周一 09-21 真调后整表换 iFinD」作废)。周六主任务失败后的每日 20:45 新鲜度兜底,重跑同一个 `_run_share_pledge_fetch`(akshare 东财单源)· 单源下它只是「同源再试一次」
- `job_fetch_share_pledge_weekly` · **keep_by_ruling** —— DEC-230 §9 补记(2026-09-23 用户拍板):质押 / 增减持 / 南向等交易所与公司披露的事实各源一致,不为口径统一换 iFinD ⇒ 现源保留(原「周一 09-21 真调后整表换 iFinD」作废)。akshare 东财单源 `stock_gpzy_pledge_ratio_detail_em` 经 `_run_share_pledge_fetch` 写 share_pledge_history 周快照(控股股东持股口径另由 17:35 `tushare_pledge_holder` 写 `pledge_holder_latest`)。2026-09-17 判据面补认经 helper 的间接调用后才进登记面,此前漏网

**C · 已换头**(2 个)—— 付费头源 helper 先于 `_safe_akshare_call` 被调,免费源只剩应急或补列。判据认的是**调用顺序**,不是注释。⚠️ 「付费写头几列 + 免费补其余列」是**两源拼行**,按 `DEC-230` 同样要换 iFinD 单写(处置列写明)。

- `job_fetch_insider_trades_eod` · 头源 `_insider_from_tushare` · **keep_by_ruling** —— DEC-230 §9 补记(2026-09-23 用户拍板):质押 / 增减持 / 南向等交易所与公司披露的事实各源一致,不为口径统一换 iFinD ⇒ 现源保留(原「周一 09-21 真调后整表换 iFinD」作废)。现状(2026-11-23 · DEC-339 · 用户(略))= tushare 头源写全部列(含职务 / 均价 / 金额)+ akshare 只补行与名字(东财源没有职务 / 变动金额 / 成交均价三列 · 这一路三列整列不写 · 插入留 NULL · 冲突不改)。此前记录:2026-09-10 真调 tushare stk_holdertrade(09-08~10)返 314 行:holder_name / holder_type / in_de / change_vol / change_ratio / avg_price / after_share;缺 holder_position(董监高职务 · 表列由 akshare「董监高职务」填)与 change_amount ⇒ 2026-09-10 换头(#550 ② · `_insider_from_tushare`):真跑 09-07~10 写 347 行,holder_type 映射成职务位(高管 / 个人股东 / 公司股东),名字从 stocks 表取,akshare 段继续补列
- `job_fetch_southbound_flow_eod` · 头源 `_southbound_from_tushare` · **keep_by_ruling** —— DEC-230 §9 补记(2026-09-23 用户拍板):质押 / 增减持 / 南向等交易所与公司披露的事实各源一致,不为口径统一换 iFinD ⇒ 现源保留(原「周一 09-21 真调后整表换 iFinD」作废)。现状(2026-11-23 · DEC-339 · 用户(略))= tushare 写净额 / 累计 · akshare 只作这两列的备源(16:35 / 21:35 COALESCE 补空格 · 06:30 表过期时晨间回补整段重写);akshare 原先补的买入 / 卖出成交额(无读方)与恒指两列(近 60 日 14.3% 有值 · 恒指另有 benchmark_quotes HSI 全量)停写 · 列与历史值不动。此前记录:2026-09-10 真调 tushare moneyflow_hsgt:south_money = 累计净买(亿)与 PG cumulative_net_buy_yi 09-08 / 09-09 逐位一致(54895.53 / 54932.73),相邻差 = PG daily_net_buy_yi(09-09 37.20)逐位一致;但 tushare 不给买入/卖出成交额与恒指两列 ⇒ 2026-09-10 换头(#550 ① · `_southbound_from_tushare`):净额 / 累计 tushare 作头(真跑写 10 行 · 09-10 = 45.51 / 54978.24),akshare 段 COALESCE 只补其余四列

**处置列的来源** = `src/fetch/self_chain_registry.py`(2026-09-10 · `#539` 后半 · 每条带一次真调证据与 pending_work 编号;处置值以 `DISPOSITIONS` 为单一真相:`switchable_pending` / `partial_paid_available` / `keep_by_ruling` / `blocked_by_quota` / `orphan_feed` / `switched_paid_head`)。🔴 印出 `未登记处置` 的 job = 判据面新扫到而登记面没跟上,`tests/unit/fetch/test_self_chain_registry.py` 会红。

