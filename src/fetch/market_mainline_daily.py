"""市场主线日表 —— 由资金定义的「今天钱在哪、第几天、龙头是谁」(DEC-233 · 2026-09-19 · 0-LLM)

## 它补的是哪条断腿

2026-09-18 决策逻辑反思(plan `pure-weaving-hellman` §2 / §5)现查了三件事:

1. 候选面三项(研判场建议 ∪ 方向内点火榜 ∪ 方向外簇上桌成员)的入口都是「点火」(`src/db/ignition.py`
   `IGNITION_SOURCES` = 首板 / N 板 / 炸板 / 放量突破 / 催化 / 锚位到价)⇒ 庭只看得见涨停票是**结构**;
2. 主线准入是产业逻辑闸(ICR R6 表:链纵深 ≥3 层 + 有业绩链主)⇒ 09-17 种业簇被「玉米跌价」否掉,
   同日种业 3 只涨停、次日两只二板;
3. `opportunity_audit` 09-16 ~ 09-18:近 10 日涨幅 top20 命中 0 ~ 1 只,`radar_blind` 75% ~ 95% vs 随机基线
   20% ~ 31% —— 仪器原话(略)。

本模块是「市场主线层」的机械备料面:**当日真涨停池**(`limit_list_daily` U ∪ Z)按同花顺概念成员
(`ths_concept_member` × `ths_concept_index`)与涨停原因词(`limit_list_daily.reason` · 全仓此前零消费方)聚簇,
逐簇算涨停家数 / 连板高度 / 龙头辨识度 / 主线第几天 / 炸板率 / 昨停溢价 / 簇级情绪周期读数 / 与研究主线重叠,
落 `market_mainline_daily`(按 trade_date 整日重写 · 幂等)+ `intraday_analysis(task_id='market_mainline_daily')`
摘要行(Cowork 直读口)。

## 怎么切簇 · 怎么认龙头(DEC-257 方案 2 · 2026-09-29 · `#777` → 🔴 DEC-307 起主线表的行 = 题材)

- **主线表的行 = 题材**(DEC-307 · `_theme_rows` · 下面「一票一源」节末):一行 = 一个题材当天的样子,家数 / 板位 / 龙头 /
  主线第几天 / 昨停溢价 / `phase_reading` / 簇档案按归属这个题材的票算;**派发判据(DEC-312 · 线状态四类:高度 / 广度 / 亏钱效应 / 昨停溢价 ·
  ≥2 类 = 线待分流 · 次日仍成立 = 派发确认 · 龙头断板只是高度里的一个事实)、降腿守卫与候选面第一项读它**(DEC-307 H ·用户2026-10-26 当场
  看了回测后选「按题材行判」:同一把尺龙头断板 t5 命中 − 无信号 概念切簇 −2.87% / −2.62% 分得开、题材页 −0.46% / −0.81%
  CI 跨 0 · `docs/audits/evidence/2026-10-26-theme-line/returns_eval_theme*.md`)。概念切簇路径(`CLUSTER_MODE = "concept"`:
  概念成员簇 + 涨停原因词簇 + 60% 重叠去重 + 簇真名规则)仍是题材候选的来源与题材页失败时的退回页(那时与改动前逐字段一致的
  对拍 `docs/audits/evidence/2026-09-29-mainline-cluster-rework/concept_equivalence.py` 只对退回页成立)。
  唯一改了的是**涨停原因词簇**(`reason:<词>`):成员 / 主线天数 / 昨停溢价 / 簇档案改按「当天为这个词涨停」逐日取票
  (`theme_history`)—— 旧口径成员只有今日涨停 ∪ 炸板,昨停溢价恒 ≈ +10%、龙头断板永远判不出(2026-09-29用户拍板(略))。
- **龙头另由同波切簇认**(`wave_leaders_of`):同一份涨停池再按 `build_clusters(mode="wave")` 切一遍 —— 两只当日涨停票
  连边 ⟺ 共享 ≥1 个题材词(`theme_keys`)∧ 首封相差 ≤ `WAVE_MINUTES` 交易分钟,连通分量成簇 —— top-`TOP_N` 同波簇的
  龙头(`leader_of` 同一把尺)= **同波龙头**。只持久化龙头,不加表不加列:
  ① 摘要行 `intraday_analysis(task_id='market_mainline_daily').data_layer.wave_leaders`(全量 · 含不在主线页任何一行的);
  ② 概念簇行 `hit_codes` 每项加 `wave_rank`(它领的同波簇名次 · 不是同波龙头 = null · **键缺 = 这班没有同波读数**),
     龙头项再加 `wave_key`;「本簇内的同波龙头」= 该行 `wave_rank` 最小的那只(`row_wave_leader`)。
  读方:预裁角色档「龙头」与高潮龙头通道认同波龙头(`court_prerank`);证据包主线页并印两种龙头。
- 为什么这么分(`returns_eval.md` · 120 个交易日 · d+1 开盘入场 · 超额 vs 沪深300):同波龙头 t1 比概念龙头
  +0.60%(95%CI [+0.18%, +1.02%]);而派发信号里唯一分得开的「龙头断板」只在概念簇上成立(t5 命中 − 无信号
  −2.54% · [−4.08%, −0.95%];同波簇上 +0.04%)。同波切法的来历:09-24「海峡两岸」11 家(9 家 14:23~14:50 同波首封)
  被概念切法切进 4 个簇,真实最大的一簇没被认出来。

## 一票一源(🔴 DEC-306 · 2026-10-26用户拍板(略)· 取代 DEC-287 §6.1 M-1 的龙头去重)

- 病:一只票挂在十几个概念上,`leader_of` 逐簇在**全部挂名成员**里选龙头 ⇒ 600178(原因「飞行汽车」)当了人形机器人簇的龙头,
  一断板连坐 58 只;M-1 只解决「同一只票被几簇同时选成龙头」,解决不了「龙头根本不是这条线的票」。
- 治法 = `apply_home_leaders`(切簇与簇内读数算完之后的最后一步 · 不加表不加列):每只票按 `home_line.home_of` 归**一条**线
  (涨停原因逐词 → 词族 / 簇名 / 别名 / 线的原因词表 / 并入名 → 主驱动 → 无线 · 认法全文在 `src/fetch/home_line.py` 模块头),
  **线的龙头 = 归这条线的当日真涨停票里的龙头**(`leader_of` 同一把尺)—— 可以不在本行概念成员里(按原因归来的),
  归属涨停票一只都没有 ⇒ 行 `leader` = None。
- 落库形态:`hit_codes[]` 每项 `home`(归属线 `cluster_key` · None = 无线)/ `home_name`;不归本线的项另带 `member_only: true` +
  `leads_cluster: <归属线名 | 无线>`(`MEMBER_ONLY_KEY` / `LEADS_KEY` · 读法与 M-1 时代相同:「它在本行只是挂名」);
  龙头换了人的行 `labels` 加 `LEADER_DEDUPE_LABEL`(「龙头按归属:…」)与一条「归属 N 家 · 挂名 M 家」读数。
  🔴 **DEC-307(2026-10-26 夜)起生产页走题材层**(`_theme_rows` · 模块 `market_theme`):一行 = 一个题材,热度读数(家数 / 板位 /
  炸板率 / 昨停溢价 / `phase_reading`)全按归属这个题材的票算;本节的 `apply_home_leaders` 只在题材页失败退回概念切簇页时跑。
- 读方:派发 / 待分流(`direction_phase_leg_guard.split_states` · 线的龙头按同一份归属现算 · 不读本行 `leader_code`)·
  预裁挂线(`court_prerank._face_row` 跳过 `member_only`)· 线键第 1 条 · 白天快核 · 证据包主线页龙头格。
  摘要行 `data_layer.leader_dedupe` 沿用键名(运维日报读它),内容是本步统计。

## 🔴 只摆读数不给结论(结构保证,不是承诺)

- 本表任何一行都**不是买入资格**:哪条是主线 / 龙头是谁 / 先手位在哪归研判场「市场主线席」与裁决庭段 B;
  买入的闸照现行四档(硬拦两类 · 默认拦可带证据推翻 · 必答读数 · 其余只印 · `gates.buy_hard_three` · DEC-341)一条不动;段位与 T≤10 是必答判断 / 默认先验,不是闸(DEC-287 E-1 · DEC-289 P6)。
- `phase_reading` 是**显示标签**(DEC-212 §1.5 同款):判据纯函数,依据全印在 `phase_basis`;它不调仓位、不否决。
- 排序只决定呈现顺序(先按当日真涨停家数,再按连板高度 / 成交额);簇与簇之间的取舍是研判场的判断。
- 🔴 **不引用系统自身决策的统计**做任何判据(plan §5.7):本模块印的板位基率全部来自全市场
  `limit_list_daily × daily_quotes` 复算(`limit-move-comprehensive` skill 同一份数),不是系统腿的胜率。

## 与 `ignition_cluster_leads` 的分工(不是第二份簇页)

`ignition_cluster_leads`(20:12)答「**研究池之外**哪个环节板块在点」(差集 · 给研判场新簇立项位);
本模块答「**全市场**今天的钱聚在哪几条题材上、各到第几天」(全集 · 含研究面内外,并标重叠)。
前者是发现新簇的线索,后者是市场主线的日更事实面;复用同一个 `lead_score`,但不互相替代。
"""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from src.core.capital_flow import DC_FILL_COUNT_SQL, FLOW_READ_VENDORS_SQL, MAIN_NET_INFLOW_SQL
from src.core.logging import get_logger
from src.core.reading_calibers import CHIP_RANGE_PCT_SQL, holders_trend, holders_trend_sql
from src.core.time_utils import today_cn
from src.db.lhb_pg import HM_SEAT_SQL, identity_label, seat_identity, seat_sql
from src.db.pool import db_session
from src.fetch.ignition_cluster_leads import lead_score
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "market_mainline_daily"
#: 每日落库 / 上页的簇数上限(全量算完只截呈现;`intraday_analysis` 摘要同此)
TOP_N = 12
#: 簇内当日真涨停 ≥ 这个数才叫「这个题材在点」(与 `ignition_cluster_leads._MIN_IGNITED` 同值)
MIN_CLUSTER_UP = 2
#: 🔴 DEC-257(2026-09-29用户拍板 · `#777`):**同波窗口**(交易分钟 · 午休 11:30~13:00 不计 · 09:30 前的竞价封板记 0)。
#:    两只票首封相差 ≤ 此值且共享题材词 ⇒ 连边。30 的依据(2026-04-07 ~ 09-28 · 120 个交易日 · 全市场 U 票对 ·
#:    题材词 = `theme_keys`):「共享题材词的票对」vs「无共享词的票对」首封间隔 CDF 之差 15 分 +0.044 → 30 分 +0.064
#:    → 35 分 +0.064 → 45 分 +0.059(30~35 是平台顶);逐段似然比 30~35 分 1.01、35~40 分 0.89 —— 再往外,同题材
#:    票对就不比随便两只票更扎堆。前后两半段(04-07~07-03 / 07-06~09-28)平台顶都在 30~35 分(+0.028~0.029 /
#:    +0.119)。取平台顶的最小值 30(窗越宽越容易串链);15 分会把 09-24「海峡两岸」同波 9 家里 14:24→14:39 的
#:    14.8 分间隔卡在线边上;45 分 60 日内 >25 家的簇从 2 个升到 4 个。证据与复算脚本
#:    `docs/audits/evidence/2026-09-29-mainline-cluster-rework/`。
WAVE_MINUTES = 30
CLUSTER_MODES: tuple[str, ...] = ("wave", "hybrid", "concept")
CLUSTER_MODE = "concept"
#: 涨停原因词簇的最低票数(词簇比概念簇噪,门槛高一档)· 概念切簇路径(`_concept_path_clusters`)用
MIN_TOKEN_CLUSTER = 3
#: 🔴 簇相位读数判据(`phase_reading` · DEC-233 2026-09-19 初值 · 2026-10-07 由字面量抽成常量登记判据五件 · 值未改)
#:    ① 定义:退潮 = 昨停溢价显著转负(DEC-272 · 下方 PREMIUM_SIG_*)∧(炸板率 ≥ 炸板线 ∨ 家数腰斩);分歧 = 炸板率 ≥ 炸板线 ∨ 显著转负;
#:       高潮 = 最高板 ≥ 高潮板数 ∨(家数 ≥ 高潮家数 ∧ 第 ≥2 天 ∧ 昨停溢价 > 高潮溢价线)
#:    ② 口径:昨停溢价 = 昨日簇内涨停票今日涨跌幅等权均值(%)· 炸板率 = 炸板 ÷(涨停 + 炸板)
#:    ③ 初值来源:DEC-233 拍板初值(非回测);DEC-253 起派发三判据 → DEC-274(2026-10-08)只认龙头断板,昨停溢价转负与退潮只印读数
#:    ④ 修正触发:周会 `query_cluster_phase_overrides` 改写登记里同一判据被改写 ≥3 次 ⇒ 复审
#:    ⑤ 变更日志:`constant_registry`(`register_constant_change.py`)
PHASE_BLOWUP_RATE_MIN = 0.30
PHASE_CLIMAX_MIN_BOARD = 4
#: 🔴 DEC-312(2026-10-28 · 铁律 51):高潮按**线内高位梯队**判 —— ≥ `PHASE_CLIMAX_MIN_BOARD` 板的封板票至少几只(逻辑初值 2:一只是个股的空间板,两只以上才是这条线的高位梯队 · 原「最高板 ≥4」单只就判高潮)
PHASE_CLIMAX_MIN_HIGH_N = 2
PHASE_CLIMAX_MIN_UP = 8
PHASE_CLIMAX_PREMIUM_MIN_PCT = 3.0
PREMIUM_MIN_N = 2
PREMIUM_SIG_MIN_N = 5
PREMIUM_SIG_Z = 2.0
#: 炸板率判「分歧 / 退潮」时分母(涨停 + 炸板)最少几家 · 不足 ⇒ 炸板率只印不判(DEC-272 ② 同批 · 9 月 18 次 ≥30% 判定里 12 次分母 ≤5)
BLOWUP_MIN_DENOM = 5
REASON_TOKEN_FAMILIES: dict[str, tuple[str, ...]] = {
    "机器人": ("机器人", "宇树", "具身", "减速器", "关节", "灵巧手"),
    # ── 2026-10-28 · 全史体检(大致按近 120 日 藏线 + 拆线 天数降序)──
    "半导体": ("半导体",),
    "算力": ("算力",),
    "PCB": ("PCB",),
    "液冷": ("液冷",),
    "光伏": ("光伏",),
    "数据中心": ("数据中心",),
    "光纤": ("光纤",),
    "储能": ("储能",),
    "光模块": ("光模块", "CPO"),
    "零售": ("零售", "百货", "商超", "超市"),
    "风电": ("风电",),
    "AI服务器": ("AI服务器",),
    "黄金": ("黄金",),
    "短剧": ("短剧",),
    "MLCC": ("MLCC",),
    "光通信": ("光通信",),
    "出版": ("出版",),
    "绿电": ("绿电",),
    "煤炭": ("煤炭",),
    "覆铜板": ("覆铜板",),
    "消费电子": ("消费电子",),
    "中药": ("中药",),
    "房地产": ("房地产",),
    "稀土": ("稀土",),
    "影视": ("影视",),
    "氢能": ("氢能",),
    "锂电池": ("锂电池",),
    "核电": ("核电",),
    "创新药": ("创新药",),
    "固态电池": ("固态电池",),
    "超级电容": ("超级电容",),
    "光刻胶": ("光刻胶",),
    "碳化硅": ("碳化硅",),
    "营销": ("营销",),
    "特斯拉": ("特斯拉",),
    "锂矿": ("锂矿",),
    "油气": ("油气",),
    "染料": ("染料",),
    "AIGC": ("AIGC",),
    "生猪": ("生猪", "猪肉"),
    # 候选检测(`family_candidates`)首跑近 20 日报出的两类 · 全史变体干净
    "AI应用": ("AI应用",),
    "物理AI": ("物理AI",),
}
REASON_TOKEN_FAMILY_EXCLUDES: dict[str, tuple[str, ...]] = {
    "机器人": (
        "回转减速器",
        "光伏减速器",
        "新能源减速器",
        "炒菜机器人",
        "扫地机器人",
        "割草机器人",
        "按摩机器人",
        "理疗机器人",
        "健康机器人",
        "机器人玩具",
        "手术机器人",
        "康复机器人",
        "麻醉机器人",
        "人工关节",
        "关节置换",
        "关节炎",
    ),
    "零售": (
        "新零售",
        "医药零售",
        "药品零售",
        "成品油零售",
        "油品零售",
        "无人零售",
        "电商零售",
        "零售电商",
        "即时零售",
        "美妆零售",
        "品牌零售",
        "零售消费",
        "精品商超",
        "会员商超",
        "家居零售",
        "眼镜零售",
        "智慧零售",
        "数字零售",
        "零售数字化",
        "珠宝",
        "服饰",
        "免税",
    ),
    "液冷": ("超充", "极充", "充电", "电池液冷板", "汽车液冷板"),
    "光伏": ("太空光伏", "卫星光伏", "剥离", "终止"),
    "算力": ("太空算力",),
    "光纤": ("激光器", "传感", "光纤级锗", "KVM"),
    "光通信": ("激光通信", "可见光通信"),
    "半导体": (
        "收购",
        "并购",
        "投资",
        "参股",
        "入股",
        "合资",
        "转型",
        "注入",
        "半导体照明",
        "半导体显示",
        "半导体的人",
    ),
    "房地产": ("退出", "剥离"),
    "油气": ("液化石油气",),
    "出版": ("黑神话", "背景"),
    "中药": ("牙膏",),
    "数据中心": ("REITs",),
    "储能": ("数据中心（储能",),
    "营销": ("房地产",),
    "AI应用": ("参股",),
    "物理AI": ("澄清",),
}
#: 🔴 **审过、不并的泛词**(2026-10-28 全史体检 · 同批用户拍板)· 核心词 → 为什么不并 ——
#:    这些词「藏线 / 拆线」天数不少,但包含它的写法是**不同的线**,并了会把几条线揉成一条(比拆开更错)。
#:    读方:`family_candidates`(18:20 运维日报【切簇词族 · 候选】)跳过它们,免得天天报同一个已裁的词。
REASON_FAMILY_NOT_MERGED: dict[str, str] = {
    "AI": "AI应用 / AI眼镜 / AI智能体 / AI算力 / AI营销 / AIPC 是各自的线",
    "人工智能": "泛词 · 同 AI",
    "芯片": "存储芯片 / 汽车芯片 / 光芯片 / AI芯片 各是一条线",
    "新能源": "新能源汽车 与 新能源发电 / 材料 是不同的线",
    "新能源汽车": "零部件 / 电驱 / 热管理 / 销售 各归各的线",
    "化工": "精细 / 磷 / 煤 / 氟 / 氯碱化工 跟不同的价格走",
    "医药": "医药商业 / 生物医药 / 医药中间体 / 医药制造 各是一条线",
    "华为": "华为汽车 / 昇腾 / 鸿蒙 是三条线",
    "IP": "IP经济 / AIPC / DIP / BIPV 只是同字",
    "物流": "智能物流(设备)/ 冷链物流(食品)/ 跨境物流 不是一条线",
    "军工": "军工电子 / 信息化 / 装备 —— 泛词不挂到具体线上(`home_line` 认线同一原则)",
    "电商": "跨境电商 / 直播电商 / 医药电商 各是一条线",
    "包装": "包装印刷 / 金属包装 / 纸包装 跟不同的下游",
    "教育": "AI教育 / 职业教育 / 在线教育 各是一条线",
    "出海": "短剧 / 游戏 / 营销 / 储能出海 归各自的线",
    "新材料": "只是修饰语",
    "电力": "绿色电力 / 电力设备 / 电力电缆 各是一条线",
    "环保": "节能环保 / 环保设备 / 环保纸 只是同字",
    "家电": "小家电 / 家电零部件 / 家电零售 各归各的线",
    "电机": "发电机 / 汽车电机 / 特种电机 只是同字",
    "服装": "服装家纺 / 纺织 各是一条线",
    "旅游": "东北旅游 / 滨海旅游 / 文化旅游 按地域另成线",
    "游戏": "短剧游戏 / 网络游戏 / AI游戏 归不同的线",
    "燃气": "燃气轮机(装备)与 燃气表 / 燃气公司 不是一条线",
    "农药": "原药 / 制剂 / 生物农药 跟不同的价格",
    "轴承": "汽车轴承 / 风电轴承 / 机器人轴承 归各自下游的线",
    "无人机": "低空 / 反无人机 / 农业无人机 归不同的线",
    "拟收购": "资本动作 · 不是题材",
}
#: 主线天数 / 峰值家数回看窗(交易日)
LOOKBACK_TD = 15
#: 两簇入池码重叠 ≥ 此比例 ⇒ 后簇并入前簇(同两只票常同时挂在几个宽窄不一的概念上)
#: DEC-257 起同波簇用同一个比例印「并入」别名:某概念当日涨停有 ≥ 此比例落在本簇 ⇒ 它是本簇的别名(只加名字不加票)
DEDUP_OVERLAP = 0.6
#: 🔴 概念成员数超过此值 = **宽概念**(华为概念 1,035 / 芯片概念 949 / 新能源汽车 1,096 只):
#:    2026-09-18 首跑实测它们把当日七成涨停吸进一簇排第一,并把 PCB 这类窄题材整簇并掉 —— 那是背景不是主线。
#:    宽概念只印「宽概念背景」行,不参与排名、不吸并窄簇(与 `ignition_cluster_leads.lead_score` 治的是同一个病:
#:    「1,000 只的宽概念随便都有 20 只在点」)。
MAX_CLUSTER_MEMBERS = 250
#: 「并入」名单最多印几个(读方要的是「这簇还叫什么」,不是 100 个同义概念)
MERGED_PRINT_MAX = 6

HISTORY_TD = 30  # 簇档案回看(B1)· 主线第几天 / 窗内峰值仍按 LOOKBACK_TD=15 算,读数口径不变
READINGS_MAX_PER_CLUSTER = 8  # 龙头 + 首板 / 二板 / 高位卡位票
SURGE_READINGS_MAX = 6  # `#725` · 簇内未涨停强候选另占的备料席(与页上强候选段印的前 6 只同数)
SURGE_MIN_PCT = 5.0  # 簇内未涨停强候选:当日涨幅下限(A3)
SURGE_CLOSE_POS_MIN = 0.5  # 收在当日振幅的上半(0 = 最低 · 1 = 最高)
SURGE_MAX_PER_CLUSTER = 12
#: 激活判据 = DEC-233 Q2 两条 + DEC-234 B4 day-1 一条(2026-09-19用户拍板 ≥5 家:近 58 日全市场复算
#:    day-1 ≥5 家 ∧ 龙头首封 <10:00 ∧ 昨停溢价 ≥0 的簇次日仍在 43%,高于现行「连续 ≥2 天」门槛的 39%;≥4 家只 37%)
ACT_STREAK_MIN = 2
ACT_N_UP_STRONG = 8
ACT_LEADER_BOARDS_MIN = 2
ACT_DAY1_N_UP = 5
ACT_DAY1_FIRST_TIME_BEFORE = "100000"

#: 🔴 **属性标签型概念**(不是题材 · 同花顺把「参股银行 / 次新股 / 长三角一体化 / 海峡两岸」也叫概念):
#:    2026-09-19 首跑实测 `specificity` 分不开它们(参股银行 3.32 vs 网络安全 3.31 vs PCB概念 3.14),
#:    只能按名字拦。命中任一子串 ⇒ 整个概念不参与聚簇(既不排名也不作背景);
#:    它们的成员照样会落进真题材簇,所以不丢票,只丢一个错标签。
ATTRIBUTE_CONCEPT_PATTERNS: tuple[str, ...] = (
    "参股",
    "持股",
    "重仓",
    "国资",
    "国企改革",
    "央企",
    "新区",
    "自贸",
    "一体化",
    "振兴",
    "经济带",
    "大湾区",
    "一带一路",
    "次新股",
    "新股与",
    "独角兽",
    "破净",
    "高送转",
    "股权转让",
    "举牌",
    "员工持股",
    "定增",
    "并购重组",
    "壳资源",
    "摘帽",
    # 2026-09-19 首跑实测的杂签(HANDOFF-2026-09-20 §3.1 · 见到再加 · 不改算法主体):
    "物业管理",  # 09-18 世联行 / 内蒙新华 / 华纺 / 南华生物 / 经纬股份 被它吸成第一簇
    "互联网金融",  # 09-18 被并入物业管理簇
    "污水处理",  # 09-16 闽东电力(海上风电)被它挂错标签
    "海峡两岸",
    "三胎",
    "养老",
    "迪士尼",
    "埃博拉",
    "贸易战",
    "融资租赁",
    "PPP",
    "特色小镇",
    "京津冀",
    "成渝",
    "中部崛起",
    "沪深300",
    "MSCI",
    "富时",
    "标普",
    "深股通",
    "沪股通",
    "AH股",
    "B股",
    "股权激励",
    "回购",
    "转债",
    "QFII",
    "社保",
    "预盈",
    "预亏",
    "低价股",
    "百元股",
    "超跌",
    "昨日",
    "连板",
    "首板",
    "ST板块",
    "退市",
)


def is_attribute_concept(name: str) -> bool:
    """同花顺概念名是不是属性标签(不是题材)· 纯函数."""
    n = str(name or "")
    return any(pat in n for pat in ATTRIBUTE_CONCEPT_PATTERNS)


#: 早封线(HHMMSS · 首封 ≤ 此为「早封」· limit-move 板位表口径)
EARLY_SEAL_HHMMSS = "093500"
#: 封单 / 流通市值 ≥ 此为「铁板」(limit-move 板位表:封单/流通 >2%)
SEAL_RATIO_HARD = 0.02

#: 涨停原因里的**非题材词**(业绩 / 股东结构 / 板块属性 · 聚不成主线,只会把「业绩增长」当一条题材)
STOP_TOKENS: frozenset[str] = frozenset(
    {
        "业绩增长",
        "中报增长",
        "中报高增",
        "中报扭亏",
        "扭亏为盈",
        "业绩扭亏",
        "净利润增长",
        "半年报增长",
        "业绩预增",
        "经营改善",
        "订单新高",
        "产能扩张",
        "产能释放",
        "产业协同",
        "多元化布局",
        "次新股",
        "北交所次新股",
        "复牌",
        "停牌",
        "定增",
        "定增提交注册",
        "回购",
        "员工持股",
        "股权激励",
        "股权转让",
        "溢价转让",
        "控股股东变更",
        "控制权变更",
        "控股股东增持",
        "资产收购",
        "国资划转",
        "预重整",
        "国企背景",
        "国企改革",
        "央企国资",
        "上海国资",
        "深圳国资",
        "珠海国资",
        "湖北国资",
        "陕西国资",
        "大连国资",
        "福建国资",
        "甘肃国资",
        "海峡两岸",
        "全球客户",
        "海外拓展",
        "海外布局",
        "全国化扩张",
        # 🔴 #1105(2026-11-06):问财盘中「涨停原因类别」对还没归类的票给占位「其它」(11-05 单快照最多 53 只)
        #    —— 不是题材词;盘中写方已在入口清洗(`intraday_limit_watch.scrub_placeholder_reasons`),这里是夜里同源的第二道
        "其它",
        "其他",
    }
)

#: 🔴 DEC-257 · 同波连边用的**题材词**(`theme_keys`)在原因词之上再分三类(`token_kind`)。依据 = 2026-09-29 现查
#:    `limit_list_daily` 250 个交易日 U 行的原因词表(1.08 万个词):`STOP_TOKENS` 是逐词名单,同一类词大量漏网
#:    (「一季报增长」397 次 ·「中报预增」237 次 ·「央企」1,113 次都不在名单里);60 日按原名单跑同波图(30 分),
#:    07-31 被「中报预增 / 超跌反弹」串出一个 52 家的雪球簇,08-04 串出 36 家(60 日 >25 家的簇 8 个)。
#:
#: ① 非题材词(每家公司自己的事:业绩 / 财报 / 股东与资本运作 / 板块属性)—— 任何位置都不连边 · 与 `STOP_TOKENS` 同一类,按模式补全
NON_THEME_TOKEN_PATTERNS: tuple[str, ...] = (
    # 业绩 / 财报
    "季报",
    "中报",
    "年报",
    "业绩",
    "扭亏",
    "预增",
    "预盈",
    "预亏",
    "减亏",
    "亏损",
    "净利",
    "营收",
    "高增",
    "大增",
    "暴增",
    "倍增",
    # 股东 / 资本运作
    "回购",
    "定增",
    "增持",
    "减持",
    "分红",
    "股权",
    "控制权",
    "控股权",
    "实控人",
    "控股股东",
    "重整",
    "复牌",
    "停牌",
    "举牌",
    "要约",
    # 板块属性 / 市场结构
    "ST",
    "摘帽",
    "退市",
    "次新",
    "超跌",
    "破净",
    "高送转",
)
#: 「重组」单列成整词正则:公司自己的资产 / 债务重组是非题材;「重组蛋白 / 重组胶原蛋白」是生物医药题材、
#: 「兵装重组 / 能源战略重组」是集团整合题材(250 日词表:兵装重组 27 次 · 其中 12 次首因)—— 子串匹配会误伤它们
_NON_THEME_RESTRUCTURE = re.compile(
    r"^(筹划|拟)?(重大)?(资产|债务|庭外|并购)?重组"
    r"(进展|推进|复牌|完成|预案|终止|预期|获批|受理|审核|筹划)?$"
)
#: ② 属性词(地域 / 所有制)—— 同花顺多半把它们挂在原因**后面**当描述(首因占比:央企 1,113 次里 1 次 · 国企改革 609 里 1 ·
#:    北京 / 山东 / 浙江国资 ≈0% · 一带一路 7%),挂后面时会把不同题材串成一串;但它**被列为首因**时就是当天的题材
#:    (「海峡两岸」398 次里 183 次首因 · 09-24 14:23~14:50 同波 9 家全部首因)⇒ **只在它是首因时**进题材词,
#:    两只票都首因才会共享它而连边。🔴 本表与 `STOP_TOKENS` 里的地域 / 所有制词(海峡两岸 / 福建国资 …)重叠:
#:    连边口径以本表为准(它们从「永不成题材」改成「首因时才成」),`reason_tokens`(标签 / 真名计数)照旧排除。
ATTRIBUTE_TOKEN_PATTERNS: tuple[str, ...] = (
    "国资",
    "国企",
    "央企",
    "海峡两岸",
    "一带一路",
    "大湾区",
    "西部大开发",
    "乡村振兴",
    "自贸",
)

#: 全市场板位基率(`limit-move-comprehensive` skill「板位 / 形态 ↔ 主力周期段」表 · 2026-09-05 PG 复算
#: `limit_list_daily × daily_quotes` 2024-01 ~ 2026-08 · **全市场结构事实,不是系统决策统计**)
BOARD_BASE_RATES: dict[str, str] = {
    "1": "首板 T+1 涨停率 17.5% · 过夜胜率 57.5% · t20 中位 −2.7%",
    "2": "2 板 T+1 涨停率 33.1% · 跌停率 4.3% · t20 中位 −5.7%",
    "3-4": "3~4 板 T+1 涨停率 47.1% · 跌停率 9.3% / 11.9% · t20 中位 −8.7% / −12.5%",
    "5+": "5+ 板 T+1 跌停率 16.9% · t20 中位 −15.2%",
    "Z": "炸板 T+1 反包率 7.2% · 过夜胜率 37.3%",
}
#: 外部对照(连板网 2000-01 ~ 2024-01 · n=8.8 万首板段):晋级率随板位单调上升;牛熊只影响起板
EXTERNAL_PROMO_LINE = "连板网 24 年晋级率:1→2 15.6% · 2→3 34.0% · 3→4 42.2% · 4→5 44.4% · 5→6 50.9%(单调上升 · 牛熊只影响起板)"

PHASE_LABELS: dict[str, str] = {
    "launch": "启动",
    "ferment": "发酵",
    "climax": "高潮",
    "diverge": "分歧",
    "ebb": "退潮",
    "unknown": "unknown",
}

# ── SQL(全部按数据日 d 钉死 · 不 `<= d` 取最近一条 · `#474` 同规)────────────────────

_SQL_LATEST_DATA_DAY = "SELECT max(trade_date) AS d FROM limit_list_daily WHERE trade_date <= %(d)s"

_SQL_LIMIT_DAY = """
SELECT code, stock_name, industry, limit_status, limit_times, first_time, open_times,
       fd_amount, float_mv, amount, turnover_ratio, reason, pct_chg
FROM limit_list_daily
WHERE trade_date = %(d)s AND limit_status IN ('U', 'Z')
"""

#: 回看窗内每日真涨停(算主线天数 / 峰值家数 / 昨停溢价的分子)
#: DEC-257:带 `reason` —— 词簇(`reason:<词>`)的主线天数 / 昨停溢价 / 簇档案按「当天涨停原因含簇名词」逐日取票
_SQL_LIMIT_HISTORY = """
SELECT trade_date, code, limit_times, reason
FROM limit_list_daily
WHERE limit_status = 'U'
  AND trade_date <= %(d)s
  AND trade_date >= (
        SELECT min(trade_date) FROM (
            SELECT DISTINCT trade_date FROM limit_list_daily
            WHERE trade_date <= %(d)s ORDER BY trade_date DESC LIMIT %(n)s
        ) w)
"""

#: 只取**与当日涨停池有交集**的概念(全表 2,600+ 概念 × 43 万成员 · 不全拉)
_SQL_CONCEPTS = """
SELECT i.ts_code, i.name, i.specificity, count(m.code) AS n_members,
       array_agg(m.code) AS members
FROM ths_concept_index i
JOIN ths_concept_member m ON m.concept_code = i.ts_code
WHERE i.type = 'N' AND i.theme_class = 'industry'
  AND i.ts_code IN (SELECT DISTINCT concept_code FROM ths_concept_member WHERE code = ANY(%(codes)s))
GROUP BY i.ts_code, i.name, i.specificity
"""

#: 今日涨跌幅(昨停溢价的分母侧)· 取 d 与 d 的前一交易日两根
#: 🔴 2026-10-09(长假普查 A10):LAG 窗 10 → 20 自然日(春节相邻交易日隔 11 天 ⇒ 节后首日涨跌幅 NULL、昨停溢价缺)
_SQL_PCT_TODAY = """
WITH q AS (
  SELECT code, trade_date, close,
         LAG(close) OVER (PARTITION BY code ORDER BY trade_date) AS prev_close
    FROM daily_quotes
   WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - 20
)
SELECT code, CASE WHEN prev_close > 0 THEN (close / prev_close - 1.0) * 100.0 END AS pct
FROM q WHERE trade_date = %(d)s
"""

_SQL_THS_LADDER = """
SELECT ts_code, name, days, up_stat, up_nums, hot_rank
FROM limit_cpt_daily WHERE trade_date = %(d)s
ORDER BY up_nums DESC NULLS LAST, days DESC NULLS LAST
"""

_SQL_SENTIMENT = """
SELECT phase, limit_up_count, max_board_height, blowup_rate, yesterday_limit_premium, theme_top1_share, slot
FROM sentiment_phase_daily WHERE date = %(d)s AND slot IN ('verified', 'intraday')
ORDER BY (slot = 'verified') DESC, computed_at DESC LIMIT 1
"""

#: 当日跌停家数(市场头 · 连板网 24 年:零跌停日 1→2 20.5% vs 20 家跌停日 18.1% · 4 板+续板 61.6% → 39.0%)
_SQL_LIMIT_DOWN_COUNT = (
    "SELECT count(*) AS n FROM limit_list_daily WHERE trade_date = %(d)s AND limit_status = 'D'"
)

#: 簇内未涨停强候选的候选面(DEC-234 A3):成员里当日涨 ≥ min_pct 的票 + 复权 MA20 + 当日高低(daily_quotes_qfq 同坐标)
_SQL_SURGE_CANDIDATES = """
WITH b AS (
  SELECT code, trade_date, close, high, low,
         AVG(close)  OVER (PARTITION BY code ORDER BY trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) AS ma20,
         COUNT(*)    OVER (PARTITION BY code ORDER BY trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) AS nbar,
         LAG(close)  OVER (PARTITION BY code ORDER BY trade_date) AS prev_close
    FROM daily_quotes_qfq
   WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - 45
)
SELECT code, close, high, low, ma20, nbar, (close / prev_close - 1.0) * 100.0 AS pct
  FROM b
 WHERE trade_date = %(d)s AND prev_close > 0 AND (close / prev_close - 1.0) * 100.0 >= %(min_pct)s
"""

_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"

#: 成员读数(DEC-234 A2)· 全部按 ≤ d 的最近一日取 · 任一条读失败只缺那一格
#: 筹码 2026-11-06 换源(用户11-06 拍板):tushare `chip_cost_tushare_daily`(19:40 晚间槽)⇒ 16:20 首班读到的是 T−1
#:   (iFinD 时代 18:40 之前也是 T−1 · 不变),20:02 终版读当日;当日源端未发全时那一日只有部分票有行(缺的印 —)
_SQL_CHIPS = f"""
SELECT code, winner_rate, weight_avg, {CHIP_RANGE_PCT_SQL} AS chip_range_pct
  FROM chip_cost_tushare_daily
 WHERE trade_date = (SELECT max(trade_date) FROM chip_cost_tushare_daily WHERE trade_date <= %(d)s)
   AND code = ANY(%(codes)s)
"""
#: 户数趋势 = 共享口径(基档 = 间隔 ≥30 天里离 60 天最近一档 · 不许单步差 · `reading_calibers`)
_SQL_HOLDERS = holders_trend_sql(date_param="d", codes_param="codes")
#: 主力 5 日 = 「超大+大」权威口径(`capital_flow.MAIN_NET_INFLOW_SQL` · 两档任一缺 ⇒ 该日不计 · 源值列不读)
#: DEC-254:iFinD 断供日读东财补位行(`dc_n` = 5 行窗里补位几天 · 卡面印「含东财替代N日」)
_SQL_MAIN5D = f"""
SELECT code, sum(main_net) AS main5, max(trade_date) AS latest, count(*) AS n,
       {DC_FILL_COUNT_SQL} AS dc_n FROM (
  SELECT code, trade_date, source_vendor, {MAIN_NET_INFLOW_SQL} AS main_net,
         row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM ifind_individual_capital_flow_daily
   WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
     AND super_large_net_inflow IS NOT NULL AND large_net_inflow IS NOT NULL
     AND {FLOW_READ_VENDORS_SQL}) t
 WHERE rn <= 5 GROUP BY code
"""

#: 首棒(买一)席位 + 两家游资派系表认出的派系名(iFinD 优先 · 归一席位名对上)· 身份在 Python 里按 `lhb_pg.seat_identity` 判
#: 🔴 2026-11-06:原取问财「营业部类型」`dept_type` 当首棒身份 —— 龙虎榜换 tushare 后新行恒空(首棒恒印「无榜」);
#:    且旧口径首棒没被标的也印「无榜」(其实上了榜)⇒ 改按派系名认(规则 `data.lhb_seat_identity_by_faction`)
#: 🔴 2026-11-23(台账 #1250 ①):取当日全部买方席位(带 reason)⇒ `_counted_first_buyers` 只在算数的榜上挑买额最大的那一席
#:    (原 DISTINCT ON 按买额挑 ⇒ 同日两榜同在时三日累计额常比单日额大,首棒落到三天累计的买一上)
_SQL_LHB_FIRST_BUYER = f"""
SELECT i.code, i.trade_date, i.reason, i.exalter, i.buy,
       (SELECT h.hm_name FROM (
            SELECT hm_name, {HM_SEAT_SQL} AS seat, 0 AS pri FROM hot_money_detail
             WHERE code = i.code AND trade_date = i.trade_date
            UNION ALL
            SELECT hm_name, {HM_SEAT_SQL} AS seat, 1 AS pri FROM hot_money_detail_ts
             WHERE code = i.code AND trade_date = i.trade_date) h
         WHERE h.seat = {seat_sql("i.exalter")}
         ORDER BY h.pri LIMIT 1) AS hm_name
  FROM lhb_inst i
 WHERE i.trade_date = %(d)s AND i.side = 'buy' AND i.code = ANY(%(codes)s)
 ORDER BY i.code, i.buy DESC NULLS LAST
"""


def _counted_first_buyers(
    conn: Any, rows: list[dict[str, Any]], codes: list[str], as_of: date
) -> list[dict[str, Any]]:
    """首棒 = 当日**算数的榜**上买额最大的那一席(台账 #1250 ① · 哪几张榜算数只经 `lhb_pg.counted_lhb_rows`)· 一票一行."""
    from src.db.lhb_pg import counted_lhb_rows, load_counted_lhb

    keys, days = load_counted_lhb(conn, codes, as_of, as_of)
    best: dict[str, dict[str, Any]] = {}
    for r in counted_lhb_rows(rows, days, as_of=as_of, keys=keys)[0]:
        c = str(r["code"])
        if c not in best or (_f(r.get("buy")) or 0.0) > (_f(best[c].get("buy")) or 0.0):
            best[c] = r
    return list(best.values())


_SQL_NEWS_3D = """
SELECT c AS code, count(*) AS n
  FROM cls_telegraph t, unnest(t.matched_codes) AS c
 WHERE t.publish_ts >= (%(d)s::date - 3)::timestamp AND t.publish_ts < (%(d)s::date + 1)::timestamp
   AND c = ANY(%(codes)s)
 GROUP BY c
"""
_SQL_ANN_3D = """
SELECT code, count(*) AS n FROM company_announcement
 WHERE ann_date BETWEEN %(d)s::date - 3 AND %(d)s AND code = ANY(%(codes)s) GROUP BY code
"""
_SQL_RR_3D = """
SELECT code, count(*) AS n FROM research_reports
 WHERE publish_date BETWEEN %(d)s::date - 3 AND %(d)s AND code = ANY(%(codes)s) GROUP BY code
"""

_SQL_INSERT = """
INSERT INTO market_mainline_daily (
  trade_date, rank, cluster_key, cluster_name, labels, n_up, n_blowup, blowup_rate, max_board,
  leader_code, leader_name, leader_boards, leader_first_time, leader_open_times, leader_fd_yi, leader_float_mv_yi,
  streak_days, days_in_window, peak_up_in_window, premium_yesterday, premium_n, market_premium,
  market_premium_sd, premium_negative_sig, amount_yi, float_mv_median_yi,
  phase_reading, phase_basis, research_overlap, hit_codes, first_boards, second_boards, high_boards, blowup_codes,
  n_members, specificity, lead_score, member_readings, cluster_history, surge_codes, cluster_id
) VALUES (
  %(trade_date)s, %(rank)s, %(cluster_key)s, %(cluster_name)s, %(labels)s, %(n_up)s, %(n_blowup)s, %(blowup_rate)s, %(max_board)s,
  %(leader_code)s, %(leader_name)s, %(leader_boards)s, %(leader_first_time)s, %(leader_open_times)s, %(leader_fd_yi)s, %(leader_float_mv_yi)s,
  %(streak_days)s, %(days_in_window)s, %(peak_up_in_window)s, %(premium_yesterday)s, %(premium_n)s, %(market_premium)s,
  %(market_premium_sd)s, %(premium_negative_sig)s, %(amount_yi)s, %(float_mv_median_yi)s,
  %(phase_reading)s, %(phase_basis)s, %(research_overlap)s, %(hit_codes)s, %(first_boards)s, %(second_boards)s, %(high_boards)s, %(blowup_codes)s,
  %(n_members)s, %(specificity)s, %(lead_score)s, %(member_readings)s, %(cluster_history)s, %(surge_codes)s, %(cluster_id)s
)
"""

#: DEC-239 D3(选 A · 2026-09-25)· 簇 id 只按同 key 继承:前一数据日同 key 行 → 同日已有行(16:20 / 20:02 两班同 id)→ 序列新值
#: 🔴 DEC-307(2026-10-26 夜):键 = 题材键(跨日不变)⇒ 同日 → 前一数据日同键 → 最近一次同键(休眠复出)→ 跨日缝合(旧页过渡)→ 新号
_SQL_PREV_DAY_IDS = """
SELECT cluster_key, cluster_id, cluster_name, leader_code, hit_codes FROM market_mainline_daily
WHERE trade_date = (SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date < %(d)s)
  AND cluster_id IS NOT NULL
"""
RENAME_INHERIT_MIN_OVERLAP = 0.5
#: DEC-289 P2 · 不同名的两簇靠成员续接时,至少共享几只涨停成员(防两只票的小簇碰巧共享一只就误链)
#:   ① 定义:|今日 hit ∩ 昨日 hit| 下限 ② 口径:`hit_codes` 的 code 集合 ③ 初值来源:逻辑 —— 去掉同名前提后,
#:   小集合口径下 2 只的簇共享 1 只即达 0.5,误链面最大;要求共享 ≥2 把「巧合共享一只」挡在外面(非回测 · 首夜回执抽 20 例查误链)
#:   ④ 修正触发:同 `RENAME_INHERIT_MIN_OVERLAP`(换码续接 > 当日簇数 20% ⇒ 复审)⑤ 变更日志 `constant_registry`
STITCH_MIN_SHARED = 2
RENAME_SMALL_MIN_SHARED = 3
#: 🔴 DEC-307 C · 同题材键最近一次的号(任何更早的数据日 · 不限前一日)
_SQL_LATEST_KEY_IDS = """
SELECT DISTINCT ON (cluster_key) cluster_key, cluster_id FROM market_mainline_daily
WHERE trade_date < %(d)s AND cluster_id IS NOT NULL AND cluster_key = ANY(%(keys)s)
ORDER BY cluster_key, trade_date DESC
"""
_SQL_SAME_DAY_IDS = """
SELECT cluster_key, cluster_id FROM market_mainline_daily WHERE trade_date = %(d)s AND cluster_id IS NOT NULL
"""
_SQL_NEXT_IDS = (
    "SELECT nextval('market_mainline_cluster_id_seq') AS v FROM generate_series(1, %(n)s)"
)


# ── 纯函数层(可单测 · 不碰库)──────────────────────────────────────────────


def _f(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _split_reason(reason: Any) -> list[str]:
    """同花顺涨停原因 `A+B+C` → 原始词列表(去空 · 保序去重 · 不过滤 · 第一个词 = 首因)."""
    if not reason:
        return []
    out: list[str] = []
    for t in re.split(r"[+＋/、,，]", str(reason)):
        t = t.strip()
        if t and t not in out:
            out.append(t)
    return out


def reason_tokens(reason: Any) -> list[str]:
    """同花顺涨停原因 `A+B+C` → 题材词列表(去 STOP_TOKENS · 去空 · 保序去重)· 标签 / 真名计数用."""
    return [t for t in _split_reason(reason) if t not in STOP_TOKENS]


def reason_family(token: Any) -> str | None:
    """原因词 → 所属词族名(`REASON_TOKEN_FAMILIES` · 子串匹配 · 排除优先)· 不属任何族 ⇒ None(纯函数).

    🔴 2026-10-28(43 族同批 ·用户拍板):一个原词命中几族时按**最靠右**的触发词归 —— 中文复合词的中心词在后
    (「AI算力PCB」⇒ PCB · 「液冷储能」⇒ 储能 · 「黄金零售」⇒ 零售 · 「数据中心液冷」⇒ 液冷);同一结尾位置取更长的触发词,
    再同取表序在前的族。"""
    t = str(token or "").strip()
    if not t:
        return None
    z = zibei_family(
        t
    )  # 🔴 全盘复盘 12-03 · B6 / M001:「某字辈」各写法并成「炒字概念(某)」(先于子串族表)
    if z:
        return z
    best: tuple[int, int, int] | None = None
    best_fam: str | None = None
    for order, (fam, triggers) in enumerate(REASON_TOKEN_FAMILIES.items()):
        if any(x in t for x in REASON_TOKEN_FAMILY_EXCLUDES.get(fam, ())):
            continue
        for trig in triggers:
            i = t.rfind(trig)
            if i < 0:
                continue
            key = (i + len(trig), len(trig), -order)
            if best is None or key > best:
                best, best_fam = key, fam
    return best_fam


def family_new_raw_words(conn: Any, day: Any) -> list[dict[str, Any]]:
    """`day` 当日涨停 / 炸板原因里**首次**并入某词族的原词(此前任何一天都没出现过)· 运维日报读口.

    词族是子串匹配,同花顺每天都会写出新措辞;新措辞若只是同字(「炒菜机器人」)就会被静默并进簇。
    ⇒ 把「今天第一次并进来的原词 + 例票」摆出来,人看一眼是不是同一条线(不是 ⇒ 加排除词)。
    返 [{family, token, stocks: ["代码 名称", …]}],按族 / 原词排序;无新原词 ⇒ []。
    """
    seen: set[str] = set()
    today: dict[str, set[str]] = defaultdict(set)
    for r in conn.execute(
        "SELECT l.trade_date, l.code, l.reason, COALESCE(s.name, l.stock_name) AS name "
        "FROM limit_list_daily l LEFT JOIN stocks s ON s.code = l.code "
        "WHERE l.trade_date <= %s AND l.limit_status IN ('U', 'Z') AND l.reason IS NOT NULL",
        (day,),
    ).fetchall():
        row = dict(r)
        for t in reason_tokens(row["reason"]):
            if reason_family(t) is None:
                continue
            if row["trade_date"] < day:
                seen.add(t)
            else:
                today[t].add(f"{row['code']} {row['name'] or ''}".strip())
    return [
        {"family": reason_family(t), "token": t, "stocks": sorted(v)}
        for t, v in sorted(today.items(), key=lambda kv: (str(reason_family(kv[0])), kv[0]))
        if t not in seen
    ]


#: 候选词族「成过线的词」回看几个交易日(约一年 · 线词会换代,两年前的线词不再拦今天的写法)
FAMILY_CANDIDATE_LOOKBACK_TD = 250


def family_candidates_of(
    day_tokens: Mapping[str, set[str]],
    line_words: set[str],
    *,
    min_up: int = MIN_TOKEN_CLUSTER,
) -> list[dict[str, Any]]:
    """一天的「同一条线写法不同」候选(纯函数 · 2026-10-28 · 词族全史体检的日跑版).

    `day_tokens` = 当日涨停 {归一后的词: 写它的票};`line_words` = 回看窗里某天 ≥ `min_up` 只同写过的词(成过线)。
    对每个成过线的词 c(不是族名 · 不在 `REASON_FAMILY_NOT_MERGED`),当天包含 c 的其它写法(不含已归族的)与 c 合起来:
    - **藏线**:合起来 ≥ min_up 只,但任何单个写法都 < min_up ⇒ 词簇成不了线;
    - **拆线**:≥2 个写法当天各自 ≥ min_up 只 ⇒ 一条线被拆成两行。
    返 [{core, kind(藏线 / 拆线), n(合起来几只), words: [(写法, [票…])]}](按 n 降序)。
    """
    fams = set(REASON_TOKEN_FAMILIES)
    out: list[dict[str, Any]] = []
    for c in sorted(line_words):
        if len(c) < 2 or c in fams or c in REASON_FAMILY_NOT_MERGED:
            continue
        group = {t: cs for t, cs in day_tokens.items() if c in t and t not in fams}
        if len(group) < 2:  # 藏线 / 拆线都要 ≥2 个写法
            continue
        members = set().union(*group.values()) if group else set()
        mx = max((len(v) for v in group.values()), default=0)
        n_line = sum(1 for v in group.values() if len(v) >= min_up)
        kind = "藏线" if len(members) >= min_up and mx < min_up else "拆线" if n_line >= 2 else None
        if kind:
            words = sorted(group.items(), key=lambda kv: (-len(kv[1]), kv[0]))
            out.append(
                {
                    "core": c,
                    "kind": kind,
                    "n": len(members),
                    "words": [(t, sorted(v)) for t, v in words],
                }
            )
    return sorted(out, key=lambda x: (-int(x["n"]), str(x["core"])))


def family_candidates(conn: Any, day: Any) -> list[dict[str, Any]]:
    """`day` 当日的候选词族(运维日报读口 · `family_candidates_of` 的读库版):回看 `FAMILY_CANDIDATE_LOOKBACK_TD` 个交易日的涨停原因
    认「成过线的词」,当日涨停原因按词族归一后逐日数。票印「代码 名称」。"""
    rows = conn.execute(
        "WITH d AS (SELECT DISTINCT trade_date FROM limit_list_daily WHERE trade_date <= %s "
        "ORDER BY trade_date DESC LIMIT %s) "
        "SELECT l.trade_date, l.code, l.reason, COALESCE(s.name, l.stock_name) AS name "
        "FROM limit_list_daily l JOIN d ON d.trade_date = l.trade_date LEFT JOIN stocks s ON s.code = l.code "
        "WHERE l.limit_status = 'U' AND l.reason IS NOT NULL",
        (day, FAMILY_CANDIDATE_LOOKBACK_TD),
    ).fetchall()
    per_day: dict[Any, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for r in rows:
        row = dict(r)
        tag = f"{row['code']} {row['name'] or ''}".strip()
        for t in reason_tokens(row["reason"]):
            if token_kind(t) != "theme":
                continue
            per_day[row["trade_date"]][normalize_reason_token(t)].add(tag)
    line_words = {
        t for toks in per_day.values() for t, cs in toks.items() if len(cs) >= MIN_TOKEN_CLUSTER
    }
    return family_candidates_of(per_day.get(day, {}), line_words)


#: 🔴 全盘复盘 12-03 · B6 / M001:原因词「某字辈」一类(全部写法:引号 · 加号拆开后的单词 · 谐音)并成「炒字概念(某)」(字留在括号里)·
#:   全史命中原词清单(生产只读现查 @2026-12-03 · 回执列逐条):“羊”字辈 113 · 华字辈 40 · “华”字辈 33 · 龙字辈 17 · “马字辈” 2 ·
#:   羊字辈 2 · “强”字辈 1 · “马”字辈 1 · “羊字辈” 1 · 腾字辈 1 · 阳字辈 1(谐音 ⇒ 羊)· 「中字头」不是这一类(政策题材 · 不并)
ZIBEI_RE = re.compile(r"^[“”\"'‘’]*([^\W\d_])[“”\"'‘’]*字辈[“”\"'‘’]*$")
#: 谐音并字(行为表 B6「谐音如『阳字辈』」)
ZIBEI_HOMOPHONE: dict[str, str] = {"阳": "羊"}
ZIBEI_FAMILY_FMT = "炒字概念({})"
#: 线键改名表(旧键 ⇒ 新键 · 改名日 2026-12-03 · 线身份跨日连续:生命周期天数按成员涨停记、不受键名影响;
#:   旧键上的防抖记忆 / 近 10 日峰值经 `alias_key` 接到新键)
REASON_KEY_ALIASES_SINCE = "2026-12-03"


def zibei_family(token: Any) -> str | None:
    """「某字辈」⇒「炒字概念(某)」(纯函数 · 不是这一类 ⇒ None)."""
    m = ZIBEI_RE.match(str(token or "").strip())
    if not m:
        return None
    ch = ZIBEI_HOMOPHONE.get(m.group(1), m.group(1))
    return ZIBEI_FAMILY_FMT.format(ch)


def alias_key(key: Any) -> str:
    """线键改名(纯函数):`reason:<某字辈的任一写法>` ⇒ `reason:炒字概念(某)` · 其余原样."""
    k = str(key or "")
    if k.startswith("reason:"):
        z = zibei_family(k.split(":", 1)[1])
        if z:
            return f"reason:{z}"
    return k


def normalize_reason_token(token: Any) -> str:
    """词簇键用的词(纯函数 · 2026-10-04用户拍板 · 修复项 13):属某词族 ⇒ 族名;否则原词(strip 后)不变 ·
    🔴 全盘复盘 12-03 · B6 / M001:「某字辈」各写法 ⇒「炒字概念(某)」."""
    t = str(token or "").strip()
    return zibei_family(t) or reason_family(t) or t


def _anchor_in(anchor: str, raw: list[str]) -> bool:
    """原因词列表(任何位置)命中簇名词:整词命中;簇名词是族名 ⇒ 族内任一原因词也算(修复项 13 · 纯函数)."""
    if anchor in raw:
        return True
    return anchor in REASON_TOKEN_FAMILIES and any(reason_family(t) == anchor for t in raw)


def family_cluster_name(
    fam: str, words: dict[str, set[str]], hit: list[str]
) -> tuple[str, list[str]]:
    """词族簇(`reason:<族名>`)的名字与标签(纯函数 · 2026-10-04用户拍板 · 修复项 13).

    `words` = 族内原词 → 当天写这个词的票;`hit` = 簇内涨停票(强度序)。
    - 簇名 = 族内**多数**涨停成员共享的原词(≥ `REASON_NAME_MIN_VOTES` 票 ∧ ≥ 1/2 · 与 `apply_true_name` 同一把尺 ·
      「簇名 = 多数成员涨停原因词」不破);凑不出多数 ⇒ 族名(族内每只票的原因都含族词,族名是它们唯一的公共项)。
    - 标签 = 一格「词族:<族名>(原词/原词/…)」(原词按涨停家数降序 · 同数按强度序先出现的):页上看得见归一了哪些词;
      认线(`home_line.word_match` 词族档)读的是族锚与族表,这格只给人看归一了哪些词(DEC-306)。
    """
    hs = set(hit)
    order = {c: i for i, c in enumerate(hit)}
    ranked = sorted(
        ((w, cs & hs) for w, cs in words.items() if cs & hs),
        key=lambda x: (-len(x[1]), min(order[c] for c in x[1]), x[0]),
    )
    name = fam
    if ranked and not fam.startswith(ZIBEI_FAMILY_FMT.split("{")[0]):
        top_word, top_codes = ranked[0]
        if len(top_codes) >= REASON_NAME_MIN_VOTES and len(top_codes) * 2 >= len(hit):
            name = top_word
    labels = [f"词族:{fam}(" + "/".join(w for w, _ in ranked) + ")"] if ranked else []
    return name, labels


def token_kind(token: str) -> str:
    """原因词三分类(纯函数 · DEC-257):`non_theme` 非题材 / `attribute` 属性(地域 · 所有制)/ `theme` 题材.

    先后次序即优先级:非题材模式(「国资定增 / 央企回购」是资本运作,不是属性)→ 属性模式 → `STOP_TOKENS` 名单 → 题材。
    """
    t = str(token or "").strip()
    if not t:
        return "non_theme"
    if any(p in t for p in NON_THEME_TOKEN_PATTERNS) or _NON_THEME_RESTRUCTURE.match(t):
        return "non_theme"
    if any(p in t for p in ATTRIBUTE_TOKEN_PATTERNS):
        return "attribute"
    if t in STOP_TOKENS:
        return "non_theme"
    return "theme"


def theme_keys(reason: Any) -> list[str]:
    """涨停原因 → 同波连边用的题材词(纯函数 · DEC-257 · 保序去重).

    题材词任何位置都收;属性词只在它是**首因**(原因串第一个词)时收 —— 于是两只票只有都把它列为首因才共享它;
    非题材词不收。返空 = 这只票没有可连边的原因词(走兜底)。
    """
    out: list[str] = []
    for i, t in enumerate(_split_reason(reason)):
        kind = token_kind(t)
        if (kind == "theme" or (kind == "attribute" and i == 0)) and t not in out:
            out.append(t)
    return out


def trading_minutes(first_time: Any) -> float | None:
    """首封时间 `HHMMSS` → 自 09:30 起的交易分钟(纯函数 · 午休 11:30~13:00 不计 · 09:30 前 = 0 · 解析不了 None)."""
    s = re.sub(r"\D", "", str(first_time or ""))
    if len(s) == 5:
        s = "0" + s
    if len(s) != 6:
        return None
    h, m, sec = int(s[:2]), int(s[2:4]), int(s[4:])
    if h > 23 or m > 59 or sec > 59:
        return None
    x = h * 60 + m + sec / 60.0
    if x <= 9 * 60 + 30:
        return 0.0
    if x <= 11 * 60 + 30:
        return x - (9 * 60 + 30)
    if x < 13 * 60:
        return 120.0
    return min(120.0 + x - 13 * 60, 240.0)


def wave_components(
    times: dict[str, float], keys: dict[str, list[str]], window: float = WAVE_MINUTES
) -> list[set[str]]:
    """同波连通分量(纯函数 · DEC-257):两只票连边 ⟺ 共享 ≥1 个 key ∧ 首封相差 ≤ window 交易分钟.

    按 key 分组、组内按时间排、相邻两只 Δt ≤ window 就并 —— 与两两比较得到同一个连通结果
    (同一 key 下两只票 Δt ≤ window ⇒ 它们之间每个相邻间隔都 ≤ window)。返按(家数降序, 最小码)排好的分量。
    """
    parent = {c: c for c in times}

    def _find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_key: dict[str, list[tuple[float, str]]] = defaultdict(list)
    for c, t in times.items():
        for k in keys.get(c) or ():
            by_key[k].append((t, c))
    for lst in by_key.values():
        lst.sort()
        for (t1, c1), (t2, c2) in zip(lst, lst[1:], strict=False):
            if t2 - t1 <= window:
                a, b = _find(c1), _find(c2)
                if a != b:
                    parent[max(a, b)] = min(a, b)
    groups: dict[str, set[str]] = defaultdict(set)
    for c in times:
        groups[_find(c)].add(c)
    return sorted(groups.values(), key=lambda s: (-len(s), min(s)))


def anchor_of(cluster_key: str) -> str | None:
    """词簇 key(`reason:<词>` / 同名第二波 `reason:<词>@HHMM`)→ 词;概念码 → None(纯函数)."""
    k = str(cluster_key or "")
    if not k.startswith("reason:"):
        return None
    return k[len("reason:") :].split("@", 1)[0] or None


def anchor_hit(anchor: str, reason: Any) -> bool:
    """这条涨停原因算不算「命中簇名词」(纯函数 · 与连边同一口径):属性词须是首因,其余任何位置.

    簇名词是词族名(`reason:机器人` · 2026-10-04 修复项 13)⇒ 族内任一原因词都算命中(`_anchor_in`)。
    """
    raw = _split_reason(reason)
    if not raw or not anchor:
        return False
    if token_kind(anchor) == "attribute":
        return raw[0] == anchor
    return _anchor_in(anchor, raw)


def strength_key(r: dict[str, Any]) -> tuple[int, str, float]:
    """簇内排序键:连板数降序 → 首封时间升序 → 封单/流通降序(纯函数)."""
    boards = int(r.get("limit_times") or 0) if r.get("limit_status") == "U" else 0
    ft = str(r.get("first_time") or "999999")
    fd, fmv = _f(r.get("fd_amount")), _f(r.get("float_mv"))
    ratio = (fd / fmv) if (fd and fmv) else 0.0
    return (-boards, ft, -ratio)


def carry_line(prev: dict[str, Any] | None) -> bool:
    """上一数据日这条线够线状态判至少一类 ⇒ 今天一家没封也留行(纯函数 · DEC-312 · 2026-10-30).

    `prev` = 上一数据日这条线的 {boards: 龙头板数, n_up: 归属封板家数}(`market_theme.recent_themes`)。
    够判 = 最高 ≥ `LINE_HEIGHT_MIN_PREV_BOARD` 板(H 高度可判)或封板 ≥ `LINE_BREADTH_MIN_PREV` 家(B 广度可判)——
    门槛跟线状态自己走;原「龙头 ≥2 板」是 R3 断板读数的门槛,第一天的线(全是首板)次日死掉时整行消失、
    线状态无处可判(10-28 PCB #737 封 4 家 · 10-29 PCB / 覆铜板跌停 6 只却没有行)。
    """
    from src.fetch.line_state import LINE_BREADTH_MIN_PREV, LINE_HEIGHT_MIN_PREV_BOARD

    if not prev:
        return False
    return (
        int(prev.get("boards") or 0) >= LINE_HEIGHT_MIN_PREV_BOARD
        or int(prev.get("n_up") or 0) >= LINE_BREADTH_MIN_PREV
    )


def leader_of(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """簇内龙头 = 连板最高 → 首封最早 → 封单/流通最厚(只在当日真涨停 U 行里选;炸板不当龙头)."""
    ups = [r for r in rows if r.get("limit_status") == "U"]
    if not ups:
        return None
    r = sorted(ups, key=strength_key)[0]
    fd, fmv = _f(r.get("fd_amount")), _f(r.get("float_mv"))
    ratio = (fd / fmv) if (fd and fmv) else None
    ft = str(r.get("first_time") or "")
    basis: list[str] = [f"{int(r.get('limit_times') or 1)}板"]
    if ft:
        basis.append(f"首封{ft[:2]}:{ft[2:4]}" + ("(早封)" if ft <= EARLY_SEAL_HHMMSS else ""))
    if r.get("open_times") is not None:
        basis.append("未开板" if int(r["open_times"]) == 0 else f"开板{int(r['open_times'])}次")
    if ratio is not None:
        basis.append(
            f"封单/流通 {ratio * 100:.1f}%" + ("(铁板)" if ratio >= SEAL_RATIO_HARD else "")
        )
    if fmv:
        basis.append(f"流通 {fmv / 1e8:.0f} 亿")
    return {
        "code": str(r["code"]),
        "name": str(r.get("stock_name") or ""),
        "boards": int(r.get("limit_times") or 1),
        "first_time": ft or None,
        "open_times": int(r["open_times"]) if r.get("open_times") is not None else None,
        "fd_yi": round(fd / 1e8, 3) if fd else None,
        "float_mv_yi": round(fmv / 1e8, 1) if fmv else None,
        "seal_ratio": round(ratio, 4) if ratio is not None else None,
        "basis": " · ".join(basis),
    }


def phase_reading(
    *,
    streak_days: int,
    n_up: int,
    peak_up: int | None,
    max_board: int | None,
    blowup_rate: float | None,
    premium_yesterday: float | None,
    premium_negative_sig: bool | None = None,
    premium_n: int | None = None,
    market_premium: float | None = None,
    blowup_denom: int | None = None,
    n_high: int | None = None,
) -> tuple[str, str]:
    """簇级情绪周期读数(纯函数 · **显示标签不是闸**)· 返 (phase, basis).

    判据是博弈读数不是筹码 / 估值读数(plan §5.1 ③):
    - `ebb` 退潮:昨停溢价**显著转负**(DEC-272 ② · `premium_negative_sig`)∧(炸板率 ≥ 30% ∨ 本波家数腰斩)
    - `diverge` 分歧:炸板率 ≥ 30%(分母 ≥ `BLOWUP_MIN_DENOM`)∨ 昨停溢价显著转负
    —— 显著转负 = 簇溢价 − 全市场溢价 < −Z×sd/√n 且 n ≥ 5(调用方算好传入);溢价为负但不显著 ⇒ 只印读数,当无信号
    - `climax` 高潮:**线内 ≥4 板的封板票 ≥ 2 只**(`n_high` · DEC-312:单只空间板高只印「最高 X 板」)∨(家数 ≥ 8 ∧ 第 ≥2 天 ∧ 昨停溢价 > 3%)
    - `ferment` 发酵:第 ≥2 天 ∧ 昨停溢价 ≥ 0(或无昨停可比)
    - `launch` 启动:第 1 天
    ⚠️ 「人气榜前列」「连板高位」**不**单独构成退潮 / 派发证据 —— 它们是主升期的形状(DEC-233 Q3)。
    """
    b = int(max_board or 0)
    z = blowup_rate
    p = premium_yesterday
    basis = (
        f"第{streak_days}天 · 家数{n_up}"
        + (f"/峰{peak_up}" if peak_up else "")
        + f" · 最高{b}板"
        + (f" · ≥{PHASE_CLIMAX_MIN_BOARD}板{n_high}只" if n_high is not None else "")
        + (f" · 炸板率{z * 100:.0f}%" if z is not None else " · 炸板率—")
        + (
            f" · 昨停溢价{p:+.1f}%"
            + (f"(n{premium_n}" if premium_n is not None else "(n?")
            + (f" · 全市场{market_premium:+.1f}%" if market_premium is not None else "")
            + (" · 显著转负" if premium_negative_sig else "")
            + ")"
            if p is not None
            else f" · 昨停溢价—(昨日簇内涨停不足{PREMIUM_MIN_N}只)"
        )
    )
    if n_up <= 0:
        return "unknown", basis
    halved = bool(peak_up) and n_up * 2 <= int(peak_up or 0) and streak_days >= 2
    blow = (
        z is not None
        and z >= PHASE_BLOWUP_RATE_MIN
        and (blowup_denom is None or blowup_denom >= BLOWUP_MIN_DENOM)
    )
    sig = bool(premium_negative_sig)
    if sig and (blow or halved):
        return "ebb", basis
    if blow or sig:
        return "diverge", basis
    if int(n_high or 0) >= PHASE_CLIMAX_MIN_HIGH_N or (
        n_up >= PHASE_CLIMAX_MIN_UP
        and streak_days >= 2
        and p is not None
        and p > PHASE_CLIMAX_PREMIUM_MIN_PCT
    ):
        return "climax", basis
    if streak_days >= 2:
        return "ferment", basis  # 溢价为负但不显著 = 无信号(DEC-272 ②),不再落 unknown
    if streak_days <= 1:
        return "launch", basis
    return "unknown", basis


def _merged_label(merged: list[str]) -> str:
    extra = f"…+{len(merged) - MERGED_PRINT_MAX}" if len(merged) > MERGED_PRINT_MAX else ""
    return "并入:" + "/".join(merged[:MERGED_PRINT_MAX]) + extra


@dataclass
class Cluster:
    key: str
    name: str
    labels: list[str] = field(default_factory=list)
    hit: list[str] = field(default_factory=list)  # 当日真涨停(U)· 按强度序
    blowup: list[str] = field(default_factory=list)  # 当日炸板(Z)
    members: set[str] = field(default_factory=set)  # 概念全体成员(词簇 = hit ∪ blowup)
    n_members: int = 0
    specificity: float | None = None
    merged: list[str] = field(default_factory=list)
    alias: str | None = None
    #: 成员涨停原因各异、凑不出多数词 ⇒ 概念只是包装 · 机器不自动激活(仍印在页上给市场主线席看)
    heterogeneous: bool = False


def reason_agreement(cl: Cluster, by_code: dict[str, dict[str, Any]]) -> tuple[int, int]:
    """簇内涨停成员里,`limit_list_daily.reason`(市场自己给的涨停理由)含簇名 / 标签任一词的家数(纯函数)· 返 (一致, 总).

    `#724`(2026-09-20 市场主线席逐条核):12 簇里 7 簇的概念标签与市场给的涨停理由对不上(002298 挂网安 / 智交 /
    新型城镇化三簇而 reason=算力基础设施)。DEC-234 B4 激活判据只读板面,不读这一格 —— **本函数只产读数印在页上**
    (证据摆全 · DEC-227),不改激活闸(改闸是用户拍板的事,提案见 2026-09-23 交接件)。
    词簇(`reason:<词>`)数「原因串含簇名词」的家数 —— 旧词簇按定义 100%,DEC-257 同波簇是连通分量
    (A、B 共享甲 · B、C 共享乙 也连成一簇),不再按定义 100%,如实数;宽概念背景簇不算。
    """
    if not cl.hit:
        return 0, 0
    anchor = anchor_of(cl.key)
    if anchor:
        n_in = sum(
            1
            for c in cl.hit
            if _anchor_in(anchor, _split_reason((by_code.get(c) or {}).get("reason")))
        )
        return n_in, len(cl.hit)
    toks = {
        t
        for t in [cl.name, *cl.labels]
        if t and t not in ("宽概念背景",) and not t.startswith("并")
    }
    toks = {t.replace("概念", "") for t in toks if len(t.replace("概念", "")) >= 2}
    agree = 0
    for c in cl.hit:
        reason = str((by_code.get(c) or {}).get("reason") or "")
        if reason and any(t in reason for t in toks):
            agree += 1
    return agree, len(cl.hit)


def reason_agreement_labels(cl: Cluster, by_code: dict[str, dict[str, Any]]) -> list[str]:
    """`#724` 读数标签:`理由一致 a/n`;a/n < 1/2 再加 `⚠️标签≠涨停理由`(只印不闸)."""
    a, n = reason_agreement(cl, by_code)
    if n == 0:
        return []
    out = [f"理由一致 {a}/{n}"]
    if a * 2 < n:
        out.append("⚠️标签≠涨停理由")
    return out


def line_labels(cl: Cluster) -> list[str]:
    """一条线落库 `labels` 里**认线要读的那几格**(簇标签 + 并入名 · 纯函数 · DEC-306):夜表行与盘中快照读同一份 ⇒
    `home_line.home_of` 在两处对同一个原因认出同一条线(读数标签 `理由一致 a/n` 另拼在夜表行上,认线不读它)."""
    return cl.labels + ([_merged_label(cl.merged)] if cl.merged else [])


def home_view(cl: Cluster) -> dict[str, Any]:
    """簇 → `home_line.home_of` 读的行形态(键 / 名 / 认线标签 / 当日涨停家数 · 与夜表行同名字段 · DEC-306)."""
    return {
        "cluster_key": cl.key,
        "cluster_name": cl.name,
        "labels": line_labels(cl),
        "n_up": len(cl.hit),
    }


def _cluster_sort_key(
    cl: Cluster, by_code: dict[str, dict[str, Any]]
) -> tuple[int, int, float, str]:
    """簇排序键:当日真涨停家数 → 连板高度 → 密度(家数 / 成员数)降序 → key(只决定呈现顺序)."""
    boards = max((int(by_code[c].get("limit_times") or 1) for c in cl.hit), default=0)
    dens = len(cl.hit) / cl.n_members if cl.n_members else 0.0
    return (-len(cl.hit), -boards, -dens, cl.key)


def build_clusters(
    day_rows: list[dict[str, Any]],
    concept_rows: list[dict[str, Any]],
    *,
    min_up: int = MIN_CLUSTER_UP,
    min_token: int = MIN_TOKEN_CLUSTER,
    overlap: float = DEDUP_OVERLAP,
    max_members: int = MAX_CLUSTER_MEMBERS,
    wave_minutes: float = WAVE_MINUTES,
    mode: str = CLUSTER_MODE,
) -> tuple[list[Cluster], list[Cluster]]:
    """当日涨停池 + 概念成员 → (主线候选簇, 宽概念背景簇)· 纯函数.

    `mode`(`CLUSTER_MODES` · 默认 `CLUSTER_MODE`):
    - `concept`(🔴 生产 · DEC-257 方案 2):DEC-233 概念切簇整日全量(`_concept_path_clusters` · 与改动前逐簇一致);
    - `wave`(DEC-257 · 只用来认同波龙头 `wave_leaders_of`):当日 U 票两两连边 ⟺ 共享 ≥1 个题材词(`theme_keys`)
      ∧ 首封相差 ≤ `wave_minutes` 交易分钟;连通分量 U ≥ min_up 成簇(`_wave_cluster` 起名);炸板 Z 按
      「同波 ∧(共享题材词 ∨ 属于簇的特征概念)」挂进 blowup(`_attach_blowups`);首封时间解析不了 / 没有题材词的
      U 票退回概念聚簇路径兜底(不许丢票 · 整日原因词或首封时间缺失时输出与概念切簇同一套);
    - `hybrid`:同波先成簇,连不上任何同波簇的 U 票(同波图孤票 + 兜底票)再走概念路径,炸板照同波挂法(回测用)。
    宽概念(成员 > max_members)只作背景(不排名、不起名、不吸并)· 簇间按家数 → 连板高度 → 密度排 · 当日 key 唯一
    (同一个名字的第二波改 `<key>@HHMM`,见 `_dedupe_keys` · 概念切簇结构上不撞 key)。
    """
    by_code = {str(r["code"]): r for r in day_rows}
    ups = {c for c, r in by_code.items() if r.get("limit_status") == "U"}
    zs = {c for c, r in by_code.items() if r.get("limit_status") == "Z"}
    if not ups:
        return [], []

    def _ordered(codes: set[str]) -> list[str]:
        return sorted(codes, key=lambda c: strength_key(by_code[c]))

    narrow: list[dict[str, Any]] = []
    broad: list[Cluster] = []
    for row in concept_rows:
        if is_attribute_concept(str(row.get("name") or "")):
            continue
        members = {str(x) for x in (row.get("members") or [])}
        n_mem = int(row.get("n_members") or len(members))
        if n_mem > max_members:
            # 宽概念 = 背景:只记家数与最高板,不排名不吸并不起名(头注 MAX_CLUSTER_MEMBERS)
            hit = members & ups
            if len(hit) >= min_up:
                broad.append(
                    Cluster(
                        key=str(row["ts_code"]),
                        name=str(row["name"]),
                        labels=["宽概念背景"],
                        hit=_ordered(hit),
                        blowup=_ordered(members & zs),
                        members=members,
                        n_members=n_mem,
                        specificity=_f(row.get("specificity")),
                    )
                )
            continue
        narrow.append(
            {
                "ts_code": str(row["ts_code"]),
                "name": str(row["name"]),
                "members": members,
                "n_members": n_mem,
                "specificity": _f(row.get("specificity")),
                "hits": members & ups,  # 当日全部涨停里属于该概念的(别名判据用)
            }
        )
    # 概念次序 = 当日涨停家数 → 密度 → 码(起名 / 别名都按它挑,结果与输入顺序无关)
    narrow.sort(
        key=lambda k: (
            -len(k["hits"]),
            -(len(k["hits"]) / k["n_members"] if k["n_members"] else 0.0),
            k["ts_code"],
        )
    )

    if mode not in CLUSTER_MODES:
        raise ValueError(f"build_clusters mode={mode!r} 不在 {CLUSTER_MODES}")
    if mode == "concept":
        # 旧切法(DEC-233 · 概念成员簇 + 原因词簇 + 60% 去重)整日全量走
        kept = _concept_path_clusters(
            by_code, ups, zs, narrow, min_up=min_up, min_token=min_token, overlap=overlap
        )
    else:
        # ① 主路径:同波图(U 票)
        times = {c: trading_minutes(by_code[c].get("first_time")) for c in by_code}
        keys = {c: theme_keys(by_code[c].get("reason")) for c in by_code}
        wave_times: dict[str, float] = {}
        for c in ups:
            t = times[c]
            if t is not None and keys[c]:
                wave_times[c] = t
        kept = [
            _wave_cluster(comp, by_code, keys, narrow, min_up=min_up, overlap=overlap)
            for comp in wave_components(wave_times, keys, wave_minutes)
            if len(comp) >= min_up
        ]
        attached = _attach_blowups(kept, zs, times, keys, narrow, by_code, window=wave_minutes)
        # ② 余下的 U 票 ⇒ 旧概念聚簇路径(DEC-233 原样 · 只在这批票上跑 · 去重 / 防滚雪球纪律照旧)
        #    wave:只兜底首封时间 / 题材词缺失的票;hybrid:连不上任何同波簇的票全部走(含同波图里的孤票)
        if mode == "hybrid":
            leftover = ups - {c for cl in kept for c in cl.hit}
        else:
            leftover = ups - set(wave_times)
        if leftover:
            kept += _concept_path_clusters(
                by_code,
                leftover,
                zs - attached,
                narrow,
                min_up=min_up,
                min_token=min_token,
                overlap=overlap,
            )
    kept.sort(key=lambda cl: _cluster_sort_key(cl, by_code))
    broad.sort(key=lambda cl: _cluster_sort_key(cl, by_code))
    _dedupe_keys(kept, by_code)
    return kept, broad


def _wave_cluster(
    comp: set[str],
    by_code: dict[str, dict[str, Any]],
    keys: dict[str, list[str]],
    narrow: list[dict[str, Any]],
    *,
    min_up: int,
    overlap: float,
) -> Cluster:
    """一个同波连通分量 → Cluster(纯函数 · DEC-257 · 概念只作名字).

    🔴 **key 恒为 `reason:<主词>`**(簇内出现最多的题材词 · 同数取强度序里先出现的):簇是按原因词连出来的,身份就跟
    原因词走 —— 跨日「同 key 继承簇 id」(DEC-239 D3 选 A)靠市场自己的措辞延续;2026-07-06 ~ 09-28 60 个交易日实测,
    「与昨日某簇共享涨停票」的 73 个簇里同 key 召回:主词 key 58/73 = 79% vs「概念起名的簇用概念码」55/73 = 75%
    (证据脚本 ⑥;概念 ↔ 词来回切会断链,09-15 网络安全就是一例)。概念码不再当 key
    (DEC-233 表注「概念码或 reason:<词>」两种形态照旧合法 · 兜底路径照旧出概念码)。
    起名(与 2026-09-23 簇真名规则同一套判据):
    - 与簇重叠最多的窄非属性概念覆盖多数成员 ∧ 概念名本身是多数成员的涨停原因 ⇒ 用概念名(`n_members` /
      `specificity` 取该概念 ⇒ 照旧有 `lead_score`;`members` 并上概念成员 ⇒ 强候选的候选面照旧宽);
    - 否则主词当名字,覆盖多数的那个概念降为 `alias`(页印〔概念:…〕);
    - 凑不出多数词 ⇒ `heterogeneous` +「成员原因各异」(有覆盖多数的概念就沿用概念名 · 同 2026-09-23 做法)。
    `merged` = 当日涨停有 ≥ overlap 落在本簇的其他窄概念(只加名字不加票 · 防滚雪球纪律照旧)。
    """
    hit = sorted(comp, key=lambda c: strength_key(by_code[c]))
    n = len(hit)
    cnt: Counter[str] = Counter()
    for c in hit:
        for w in keys.get(c) or ():
            cnt[w] += 1
    token, top_n = cnt.most_common(1)[0]
    best: dict[str, Any] | None = None
    best_ov = 0
    for k in narrow:  # 已按 当日家数 → 密度 → 码 排好 ⇒ 同重叠取靠前的
        ov = len(k["members"] & comp)
        if ov >= min_up and ov > best_ov:
            best, best_ov = k, ov
    covers = best is not None and best_ov * 2 >= n
    name_ok = (
        best is not None
        and covers
        and sum(1 for c in hit if _name_in_reason(best["name"], by_code[c].get("reason"))) * 2 >= n
    )
    majority = top_n * 2 >= n
    concept_named = name_ok or (covers and not majority)
    if concept_named and best is not None:
        cl = Cluster(
            key=f"reason:{token}",
            name=best["name"],
            hit=hit,
            members=set(best["members"]) | set(comp),
            n_members=int(best["n_members"]),
            specificity=best["specificity"],
            heterogeneous=not name_ok,
        )
    else:
        cl = Cluster(
            key=f"reason:{token}",
            name=token,
            hit=hit,
            members=set(comp),
            n_members=n,
            specificity=None,
            alias=best["name"] if (covers and best is not None) else None,
            heterogeneous=not majority,
        )
        if cl.alias:
            cl.labels.append(f"概念:{cl.alias}")
    lab: Counter[str] = Counter()
    for c in hit:
        for t in reason_tokens(by_code[c].get("reason")):
            lab[t] += 1
    for t, m in lab.most_common(4):
        if m >= 2 and t != cl.name and t not in cl.labels:
            cl.labels.append(t)
    if cl.heterogeneous:
        cl.labels.append("成员原因各异")
    anchor_code = best["ts_code"] if (concept_named and best is not None) else None
    for k in narrow:
        if k["ts_code"] == anchor_code or k["name"] == cl.alias:
            continue
        hk = k["hits"]
        if len(hk) >= min_up and len(hk & comp) / len(hk) >= overlap:
            cl.merged.append(k["name"])
    return cl


def _attach_blowups(
    clusters: list[Cluster],
    zs: set[str],
    times: dict[str, float | None],
    keys: dict[str, list[str]],
    narrow: list[dict[str, Any]],
    by_code: dict[str, dict[str, Any]],
    *,
    window: float,
) -> set[str]:
    """炸板票挂同波簇(纯函数 · 就地改 blowup / members · 返已挂的码)· DEC-257.

    与 U 连边同一个「同波」:Z 与簇内某只 U 首封(Z = 首次触板)相差 ≤ window,且与那只 U 共享题材词 ——
    ⚠️ 炸板行 `reason` 全库恒空(2024-01 ~ 2026-09 · 1.9 万行 0 行有原因),所以实际靠第二条:
    **Z 属于簇的特征概念**(窄非属性概念 · 含簇内 ≥ max(2, ⌈n/2⌉) 只)。多簇可挂 ⇒ 挂首封最近的那簇(同距取排序靠前)。
    挂不上的 Z 留给兜底路径(旧口径:概念成员 ∩ 炸板)。
    """
    char: list[set[str]] = []
    for cl in clusters:
        hs = set(cl.hit)
        need = max(2, (len(hs) + 1) // 2)
        mem: set[str] = set()
        for k in narrow:
            if len(k["members"] & hs) >= need:
                mem |= k["members"]
        char.append(mem)
    attached: set[str] = set()
    for z in sorted(zs):
        tz = times.get(z)
        if tz is None:
            continue
        zk = set(keys.get(z) or ())
        best: tuple[float, int] | None = None
        for i, cl in enumerate(clusters):
            for u in cl.hit:
                tu = times.get(u)
                if tu is None or abs(tz - tu) > window:
                    continue
                if (zk & set(keys.get(u) or ())) or z in char[i]:
                    cand = (abs(tz - tu), i)
                    if best is None or cand < best:
                        best = cand
        if best is not None:
            clusters[best[1]].blowup.append(z)
            attached.add(z)
    for cl in clusters:
        if cl.blowup:
            cl.blowup = sorted(set(cl.blowup), key=lambda c: strength_key(by_code[c]))
            if cl.specificity is None and cl.n_members == len(cl.members):
                # 主词起名的簇:成员 = 今日涨停 ∪ 炸板(与旧词簇同口径);概念起名的簇 n_members 是概念成员数,不动
                cl.n_members = len(set(cl.members) | set(cl.blowup))
            cl.members = set(cl.members) | set(cl.blowup)
    return attached


def _concept_path_clusters(
    by_code: dict[str, dict[str, Any]],
    ups: set[str],
    zs: set[str],
    narrow: list[dict[str, Any]],
    *,
    min_up: int,
    min_token: int,
    overlap: float,
) -> list[Cluster]:
    """DEC-233 概念聚簇路径(纯函数)· `mode='concept'`(生产 · DEC-257 方案 2)整日全量走它;`wave` / `hybrid`
    只拿它兜底余下的票(ups / zs 只含那批).

    两路:① 概念成员(`ths_concept_member`)· 簇内 U ≥ min_up;② 涨停原因词 · 同词 U ≥ min_token 且不在 STOP_TOKENS
    (词先按 `REASON_TOKEN_FAMILIES` 归一:族内词同记 `reason:<族名>` · 2026-10-04 修复项 13);
    词簇与某概念簇 hit 重叠 ≥ overlap ⇒ 并入(词作 label),否则独立成簇 `reason:<词>`。
    宽窄概念重叠去重:后簇 hit 有 ≥ overlap 已在前簇 ⇒ 并入(记 merged · 分不叠加)。
    """

    def _ordered(codes: set[str]) -> list[str]:
        return sorted(codes, key=lambda c: strength_key(by_code[c]))

    raw: list[Cluster] = []
    for con in narrow:
        hit = con["members"] & ups
        if len(hit) < min_up:
            continue
        raw.append(
            Cluster(
                key=con["ts_code"],
                name=con["name"],
                hit=_ordered(hit),
                blowup=_ordered(con["members"] & zs),
                members=set(con["members"]),
                n_members=int(con["n_members"]),
                specificity=con["specificity"],
            )
        )
    token_clusters = token_clusters_of(by_code, ups, zs, min_token=min_token)
    return _merge_concept_and_token_clusters(raw, token_clusters, by_code, overlap=overlap)


def concept_theme_clusters(
    by_code: dict[str, dict[str, Any]],
    ups: set[str],
    zs: set[str],
    concept_rows: list[dict[str, Any]],
    *,
    min_up: int = MIN_CLUSTER_UP,
    max_members: int = MAX_CLUSTER_MEMBERS,
) -> list[Cluster]:
    """🔴 DEC-307 · **合并前**的每个窄概念簇(当日 U ≥ min_up)套上真名(`apply_true_name` 同一把尺 · 纯函数)——
    题材层要从每个概念簇里读出「市场把这几只票当什么交易」;60% 去重会把小概念并掉,它的真名(例:10-26「休闲零食」概念的两只
    涨停原因都是「休闲食品」)就丢了。属性概念 / 宽概念不出(包装)。"""
    out: list[Cluster] = []
    for row in concept_rows:
        name = str(row.get("name") or "")
        if is_attribute_concept(name):
            continue
        members = {str(x) for x in (row.get("members") or [])}
        if int(row.get("n_members") or len(members)) > max_members:
            continue
        hit = members & ups
        if len(hit) < min_up:
            continue
        cl = Cluster(
            key=str(row["ts_code"]),
            name=name,
            hit=sorted(hit, key=lambda c: strength_key(by_code[c])),
            blowup=sorted(members & zs, key=lambda c: strength_key(by_code[c])),
            members=members,
            n_members=int(row.get("n_members") or len(members)),
            specificity=_f(row.get("specificity")),
        )
        cnt: Counter[str] = Counter()
        for c in cl.hit:
            for t in reason_tokens(by_code[c].get("reason")):
                cnt[t] += 1
        apply_true_name(cl, cnt, by_code)
        out.append(cl)
    return out


def token_clusters_of(
    by_code: dict[str, dict[str, Any]],
    ups: set[str],
    zs: set[str],
    *,
    min_token: int = MIN_TOKEN_CLUSTER,
) -> list[Cluster]:
    """涨停原因词簇(纯函数 · 概念切簇路径的第 ② 路 · DEC-307 起题材层也直接读它):词先按词族归一,同词 U ≥ min_token 成簇
    `reason:<词>` —— 与 `_concept_path_clusters` 并入前的那一批逐簇相同(题材层要的是并入前的词簇:并进概念行后词簇的键就丢了)."""

    def _ordered(codes: set[str]) -> list[str]:
        return sorted(codes, key=lambda c: strength_key(by_code[c]))

    # 词簇
    # ⚠️ 2026-10-04用户拍板 · 全链演练修复项 13 第一档:原因词先按词族归一(`REASON_TOKEN_FAMILIES` · 族内词 ⇒
    #    同一个键 `reason:<族名>`;非族词原样)再数票 —— 门槛 min_token / 并入 overlap 不变;族簇的名字按族内多数成员
    #    原词起(`family_cluster_name`)。重大变更需用户当场拍板。
    tok_codes: dict[str, set[str]] = defaultdict(set)
    fam_words: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    first_tok: dict[str, str] = {}
    for code in ups | zs:
        _ts = reason_tokens(by_code[code].get("reason"))
        if _ts:
            first_tok[code] = _ts[0]
        for t in _ts:
            fam = reason_family(t)
            tok_codes[fam or t].add(code)
            if fam:
                fam_words[fam][t].add(code)
    # 🔴 2026-10-19用户拍板(`pending_work #975` ①):首因不是族词 ∧ 首因当天自己成了词簇(U ≥ min_token)⇒ 这只票的主线
    #    是首因那条,不再被次要的族词拉进族簇(多归属照旧只在概念簇层面发生)。10-16 #492「机器人」16 家里 6 家首因是
    #    飞行汽车 / 低空 / 汽零且各自成簇 ⇒ 机器人簇名与家数被别的线撑起来;近 30 日回放 族内涨停 168 → 149 家次、成簇
    #    24 → 22 天(消失的两天首因为机器人的只有 2 家)· 首因不成簇的部件名(丝杠 / 轴承 / 热管理)照旧进族。
    #    ⚠️ 重大变更需用户当场拍板 · 判据五件见 `REASON_TOKEN_FAMILIES` 注释 ⑤
    for fam in list(fam_words):
        _drop = {
            c
            for c in tok_codes.get(fam, set())
            if (f0 := first_tok.get(c)) is not None
            and reason_family(f0) != fam
            and len(tok_codes.get(f0, set()) & ups) >= min_token
        }
        if _drop:
            tok_codes[fam] -= _drop
            for _w in fam_words[fam].values():
                _w -= _drop
    token_clusters: list[Cluster] = []
    for t, codes in tok_codes.items():
        hit = codes & ups
        if len(hit) < min_token:
            continue
        hit_ordered = _ordered(hit)
        if t in fam_words:
            tc_name, tc_labels = family_cluster_name(t, fam_words[t], hit_ordered)
        else:
            tc_name, tc_labels = t, [t]
        token_clusters.append(
            Cluster(
                key=f"reason:{t}",
                name=tc_name,
                labels=tc_labels,
                hit=hit_ordered,
                blowup=_ordered(codes & zs),
                members=set(codes),
                n_members=len(codes),
                specificity=None,
            )
        )
    return token_clusters


def _merge_concept_and_token_clusters(
    raw: list[Cluster],
    token_clusters: list[Cluster],
    by_code: dict[str, dict[str, Any]],
    *,
    overlap: float,
) -> list[Cluster]:
    """概念簇与词簇的 60% 重叠去重 + 真名 + 同名合并(纯函数 · `_concept_path_clusters` 的后半段 · 逐字未改)."""

    def _ordered(codes: set[str]) -> list[str]:
        return sorted(codes, key=lambda c: strength_key(by_code[c]))

    def _sort_key(cl: Cluster) -> tuple[int, int, float, str]:
        return _cluster_sort_key(cl, by_code)

    raw.sort(key=_sort_key)
    kept: list[Cluster] = []
    # 🔴 保留簇的**原始** hit(不随并入膨胀):首版把被并簇的票加进主簇,后面的簇越来越容易并进去,
    #    09-18 实测「物业管理 188 只成员」滚雪球吸了当日 58/79 只涨停。并入只加别名(labels / merged),不加票。
    orig_hits: list[set[str]] = []

    def _merge_target(hs: set[str]) -> int:
        best_i, best_ov = -1, 0.0
        for i, oh in enumerate(orig_hits):
            ov = len(hs & oh) / len(hs) if hs else 0.0
            if ov >= overlap and ov > best_ov:
                best_i, best_ov = i, ov
        return best_i

    for cl in raw:
        hs = set(cl.hit)
        i = _merge_target(hs)
        if i >= 0:
            kept[i].merged.append(cl.name)
            continue
        kept.append(cl)
        orig_hits.append(hs)
    # 词簇:并入(只加 label)或独立
    for tc in sorted(token_clusters, key=_sort_key):
        i = _merge_target(set(tc.hit))
        if i >= 0:
            if tc.name not in kept[i].labels:
                kept[i].labels.append(tc.name)
            continue
        kept.append(tc)
        orig_hits.append(set(tc.hit))
    # 每簇再补 label:簇内出现 ≥2 次的题材词(市场自己的话)
    for k in kept:
        cnt: Counter[str] = Counter()
        for code in k.hit:
            for t in reason_tokens(by_code[code].get("reason")):
                cnt[t] += 1
        for t, n in cnt.most_common(4):
            if n >= 2 and t not in k.labels:
                k.labels.append(t)
        k.hit = _ordered(set(k.hit))
        apply_true_name(k, cnt, by_code)
    # 真名可能与一个独立词簇同名(词簇当时因 hit 重叠 < overlap 没并进来)⇒ 同名合并,概念簇留、词簇并入
    by_name: dict[str, Cluster] = {}
    deduped: list[Cluster] = []
    for k in kept:
        first = by_name.get(k.name)
        if first is None:
            by_name[k.name] = k
            deduped.append(k)
            continue
        first.merged.append(k.key)
        for lab in k.labels:
            if lab not in first.labels:
                first.labels.append(lab)
    deduped.sort(key=_sort_key)
    return deduped


def _dedupe_keys(clusters: list[Cluster], by_code: dict[str, dict[str, Any]]) -> None:
    """当日 `cluster_key` 唯一(表 UNIQUE (trade_date, cluster_key) · 簇 id 按 key 继承)· 就地改 · DEC-257.

    同一个主词当天可能有两波(「同原因不同波 ⇒ 不连」):排序靠前(家数多)的留原 key,后面的改 `<key>@HHMM`
    (该波最早首封)+ 标签「同词另一波 HH:MM 起」(两簇显示名可能不同 —— 一个按概念起名、一个按词起名 —— 但主词相同)。
    原 key 跨日稳定 ⇒ 主波照常继承簇 id;带 `@` 的第二波次日几乎不会再撞同一分钟 ⇒ 不会误链(DEC-239 D3「零误链」不破)。
    """
    seen: set[str] = set()
    for cl in clusters:
        if cl.key not in seen:
            seen.add(cl.key)
            continue
        fts = sorted(
            str(by_code[c].get("first_time") or "")
            for c in cl.hit
            if trading_minutes(by_code[c].get("first_time")) is not None
        )
        hhmm = re.sub(r"\D", "", fts[0]).zfill(6)[:4] if fts else ""
        base = f"{cl.key}@{hhmm}" if hhmm else f"{cl.key}@"
        new, i = base, 1
        while new in seen:
            i += 1
            new = f"{base}.{i}"
        seen.add(new)
        cl.key = new
        cl.labels.insert(0, f"同词另一波 {hhmm[:2]}:{hhmm[2:]} 起" if hhmm else "同词另一簇")


def _name_in_reason(name: str, reason: Any) -> bool:
    """概念名本身是不是这只票涨停原因的一部分(去「概念」二字 · 双向包含 · 词 ≥2 字)."""
    base = str(name or "").replace("概念", "").strip()
    if len(base) < 2 or not reason:
        return False
    text = str(reason)
    if base in text:
        return True
    return any(len(t) >= 2 and t in base for t in reason_tokens(reason))


#: DEC-264 G1(2026-10-03)· 簇按原因词起真名的最低票数:只有 1 个成员有原因时「多数」= 1 票 ⇒ 簇名 = 它的原因
#: (09-29 万科A 被 601811 的「拟收购民族出版社」命名);≥2 票才算簇的共识词,否则按概念名 + 「成员原因各异」
REASON_NAME_MIN_VOTES = 2


def apply_true_name(k: Cluster, cnt: Counter[str], by_code: dict[str, dict[str, Any]]) -> None:
    """簇真名规则(纯函数 · 就地改 Cluster · 2026-09-23用户拍板).

    第三种做法 —— 不拦、也不留给人半夜判:
    - 概念名本身就是多数成员的涨停原因 ⇒ 名字不动;
    - 否则簇内**多数**(≥ 1/2)成员共享的涨停原因词就是簇的真名,概念名降为 `alias`(页上印〔概念:…〕);
    - 凑不出多数词 ⇒ `heterogeneous=True` + label「成员原因各异」:这个概念只是把各涨各的票包在一起,
      不是今天的钱在追的东西,机器不自动激活(`activation_cell`),仍整簇印在页上。
    词簇(`reason:<词>`)按定义一致率 100%,不动。09-20 实证:12 簇里 7 簇标签与市场理由对不上
    (002298 挂网安簇 · reason=算力基础设施)—— 自动激活拿概念名建方向 = 方向图进一条名不副实的论点。
    """
    if k.key.startswith("reason:") or not k.hit:
        return
    n_hit = len(k.hit)
    name_agree = sum(
        1 for c in k.hit if _name_in_reason(k.name, (by_code.get(c) or {}).get("reason"))
    )
    if name_agree * 2 >= n_hit:
        return
    best = cnt.most_common(1)
    if (
        best
        and best[0][1] >= REASON_NAME_MIN_VOTES  # DEC-264 G1 · 最低票数
        and best[0][1] * 2 >= n_hit
        and best[0][0] != k.name
    ):
        token = best[0][0]
        k.alias = k.name
        k.name = token
        k.labels = [f"概念:{k.alias}", *[x for x in k.labels if x != token and x != k.alias]]
        return
    k.heterogeneous = True
    if "成员原因各异" not in k.labels:
        k.labels.append("成员原因各异")


def streak_and_peak(
    members: set[str],
    history: dict[date, set[str]],
    as_of: date,
    *,
    min_up: int = MIN_CLUSTER_UP,
    peak_in_streak: bool = False,
) -> tuple[int, int, int]:
    """(连续第几天, 窗内有效天数, 峰值家数)· history = {日: 当日 U 码集}(含 as_of)· 纯函数.

    `peak_in_streak=False`:峰值 = 窗内全部日子的最大家数(旧口径 · 研究脚本沿用);
    `peak_in_streak=True`:峰值只取本波连续在点的那几天(2026-10-07用户拍板 · 检查优化官 F1)——
    实证 000011 深物业A 09-28 首板:「新型城镇化」窗内峰值 7 家来自 09-16 / 09-21 别的波(照明 / 存储 / 北斗…),
    而本波 09-23 起最多 3 家 ⇒ 旧口径判「家数腰斩」成立 ⇒ 首板日 `ebb` ⇒ 机械段 distribute。
    """
    days = sorted(history)
    if as_of not in history:
        return 0, 0, 0
    counts = {d: len(members & history[d]) for d in days}
    streak = 0
    for d in reversed(days):
        if d > as_of:
            continue
        if counts[d] >= min_up:
            streak += 1
        else:
            break
    in_window = sum(1 for d in days if d <= as_of and counts[d] >= min_up)
    if peak_in_streak:
        run = [d for d in days if d <= as_of][-streak:] if streak else []
        peak = max((counts[d] for d in run), default=0)
    else:
        peak = max((counts[d] for d in days if d <= as_of), default=0)
    return streak, in_window, peak


def prior_wave_days(
    members: set[str],
    history: dict[date, set[str]],
    as_of: date,
    streak: int,
    *,
    min_up: int = MIN_CLUSTER_UP,
) -> list[date]:
    """窗内**本波之前**簇内涨停 ≥ min_up 的日子(升序 · 纯函数 · 只是读数).

    🔴 2026-10-14 监控会话:簇编号重开时机器照印「launch · 第 1 天」(`streak` 只数连续天),
    而同一批成员 15 日窗内早已点过一波 —— 10-13 染料 #398 印「启动 · 第1天」,同因涨停 09-28 2 / 09-29 3 /
    09-30 2 家、价格龙头 301190 已 +133%;「第几天(窗/峰)」列印的 `1(4/5)` 挤在括号里,研判场照「第 1 天」
    写成主攻 launch,庭靠压测才翻过来。相位判据不动(那是拍板),只把(略)这件事直白印进依据句。
    """
    days = sorted(d for d in history if d <= as_of)
    current = set(days[-streak:]) if streak else set()
    return [d for d in days if d not in current and len(members & history[d]) >= min_up]


def premium_stats(
    cluster_members: set[str], yesterday_ups: set[str], pct_today: dict[str, float]
) -> tuple[float | None, int]:
    """(昨停溢价, 样本数)· 溢价口径同 `premium_of`(样本 < `PREMIUM_MIN_N` ⇒ None),样本数照实返回."""
    xs = [pct_today[c] for c in (cluster_members & yesterday_ups) if c in pct_today]
    return (round(sum(xs) / len(xs), 2) if len(xs) >= PREMIUM_MIN_N else None), len(xs)


def market_premium_stats(pct_today: dict[str, float]) -> tuple[float | None, float | None, int]:
    """全市场昨停溢价(昨日全部涨停票今日涨跌幅等权均值)· 横截面 sd · n(纯函数 · DEC-272 ②)."""
    xs = list(pct_today.values())
    n = len(xs)
    if n < 2:
        return (round(xs[0], 2) if xs else None), None, n
    mean = sum(xs) / n
    sd = (sum((x - mean) ** 2 for x in xs) / (n - 1)) ** 0.5
    return round(mean, 2), round(sd, 2), n


def premium_negative_significant(
    prem: float | None, n: int, mkt: float | None, mkt_sd: float | None
) -> bool | None:
    """「昨停溢价转负」的机械判定(纯函数 · DEC-272 ②):簇溢价 − 全市场溢价 < −Z × sd / √n 且 n ≥ PREMIUM_SIG_MIN_N.

    算不出(簇溢价 / 全市场读数缺)⇒ None;样本不足或不显著 ⇒ False。
    """
    if prem is None or mkt is None or mkt_sd is None or n <= 0:
        return None
    if n < PREMIUM_SIG_MIN_N:
        return False
    return (prem - mkt) < -PREMIUM_SIG_Z * mkt_sd / (n**0.5)


def premium_of(
    cluster_members: set[str], yesterday_ups: set[str], pct_today: dict[str, float]
) -> float | None:
    """昨日簇内涨停票今日涨跌幅均值(%)· 样本 < `PREMIUM_MIN_N` ⇒ None(不是 0 · 一只票不代表簇)."""
    xs = [pct_today[c] for c in (cluster_members & yesterday_ups) if c in pct_today]
    return round(sum(xs) / len(xs), 2) if len(xs) >= PREMIUM_MIN_N else None


def theme_history(
    anchor: str,
    hit: list[str],
    blowup: list[str],
    day_reasons: dict[date, dict[str, Any]],
    history_boards: dict[date, dict[str, int]],
    as_of: date,
    base: set[str] | None = None,
) -> tuple[set[str], dict[date, set[str]], dict[date, dict[str, int]]]:
    """词簇(`reason:<词>`)的逐日题材票(纯函数 · DEC-257):某日涨停且当天原因串命中簇名词(`anchor_hit`)的票.

    返 (成员, {日: 题材票}, {日: {题材票: 板数}}):成员 = 窗内全部题材票 ∪ 今日簇票 ∪ `base`(概念起名的簇传概念成员)
    —— 只用作强候选的候选面;主线第几天 / 峰值 / 昨停溢价 / 簇档案都按「当天为这个词涨停」逐日数(逐日集合 ⊆ 成员,
    并上概念成员不改这几个数)。旧词簇的成员只有**今日**涨停 ∪ 炸板,昨停溢价只能从今日又涨停的票里取(恒偏高),
    本函数治的就是它。今日一格再并上「原因串含簇名词」的簇内票(兜底路径的旧词簇可能以非首因的属性词为名),
    保证今日家数不低于簇内含该词的家数。
    """
    per_day: dict[date, set[str]] = {
        d: {c for c, reason in m.items() if anchor_hit(anchor, reason)}
        for d, m in day_reasons.items()
    }
    today = day_reasons.get(as_of) or {}
    per_day[as_of] = per_day.get(as_of, set()) | {
        c for c in hit if _anchor_in(anchor, _split_reason(today.get(c)))
    }
    members = set().union(*per_day.values()) | set(hit) | set(blowup) | set(base or ())
    boards = {
        d: {c: b for c, b in m.items() if c in per_day.get(d, set())}
        for d, m in history_boards.items()
    }
    return members, per_day, boards


def board_bucket(boards: int | None) -> str:
    b = int(boards or 0)
    if b <= 1:
        return "1"
    if b == 2:
        return "2"
    if b <= 4:
        return "3-4"
    return "5+"


# ── 主流程 ─────────────────────────────────────────────────────────────


def _research_overlap(conn: Any) -> dict[str, set[str]]:
    """code → {direction_key} · 研究面成员(key_stocks ∪ 链图 · 复用 direction_ignition · 读失败只少这一段)."""
    out: dict[str, set[str]] = defaultdict(set)
    try:
        from src.fetch.direction_ignition import load_direction_members

        for dm in load_direction_members(conn):
            for code, srcs in dm.members.items():
                # 🔴 2026-10-09(`#851` ① · 10-08 夜研判场实测):只认**研究面**(key_stocks ∪ 链图 · 全系统同一口径)。
                #    原把概念映射成员也算进来 ⇒ 簇 288 固态电池因并入概念含「液冷服务器」被标成与 ai_compute /
                #    domestic_compute 重叠,domestic 席核重叠成员 0 命中。概念映射只作反向验证,不是成员集。
                if {"key_stocks", "chain"} & set(srcs):
                    out[str(code)].add(dm.key)
    except Exception as e:  # noqa: BLE001 · 旁路范式:重叠标读不到就空,不阻断主线表
        logger.warning(
            f"{TASK_ID} · 研究主线成员读取失败(重叠列留空)· {type(e).__name__}: {e!s:.120}"
        )
    return out


def _latest_data_day(conn: Any, d: date) -> date:
    row = conn.execute(_SQL_LATEST_DATA_DAY, {"d": d}).fetchone()
    v = row.get("d") if row else None
    return v if isinstance(v, date) else d


def activation_eligible(
    *,
    streak_days: int,
    n_up: int,
    max_board: int | None,
    leader_first_time: str | None,
    premium_yesterday: float | None,
) -> tuple[bool, str]:
    """一条市场主线簇今晚达不达「激活判据」· 纯函数 · 返 (能否, 依据).

    🔴 DEC-239 D3(2026-09-25 · DEC-242):✓ **只是读数**,簇**不再立成 active_direction**(簇只住主线表;
    市场主线席据 ✓ 排先手位 / 建议进庭;现存簇方向已 parked 可回滚)。判据本身(DEC-233 Q2 两条 + DEC-234 B4)不变。

    三条「或」(DEC-233 Q2 两条 + DEC-234 B4 day-1 一条 · 2026-09-19用户拍板):
    ① 连续 ≥ ACT_STREAK_MIN 天;② 单日 ≥ ACT_N_UP_STRONG 家 ∧ 龙头 ≥ ACT_LEADER_BOARDS_MIN 板;
    ③ day-1:单日 ≥ ACT_DAY1_N_UP 家 ∧ 龙头首封 < 10:00 ∧ 昨停溢价 ≥ 0(或无昨停可比)。
    ✓ ≠ 下注:候选面第一项直接读主线页(不经方向图),下注仍走庭三道闸。
    """
    if streak_days >= ACT_STREAK_MIN:
        return True, f"连续第{streak_days}天(Q2 ①)"
    if n_up >= ACT_N_UP_STRONG and int(max_board or 0) >= ACT_LEADER_BOARDS_MIN:
        return True, f"单日{n_up}家 ∧ 龙头{int(max_board or 0)}板(Q2 ②)"
    ft = str(leader_first_time or "")
    early = bool(ft) and ft < ACT_DAY1_FIRST_TIME_BEFORE
    prem_ok = premium_yesterday is None or premium_yesterday >= 0
    if n_up >= ACT_DAY1_N_UP and early and prem_ok:
        return (
            True,
            f"day-1:{n_up}家 ∧ 首封{ft[:2]}:{ft[2:4]} ∧ 昨停溢价{'—' if premium_yesterday is None else f'{premium_yesterday:+.1f}%'}(B4)",
        )
    why = []
    if n_up < ACT_DAY1_N_UP:
        why.append(f"家数{n_up}<{ACT_DAY1_N_UP}")
    if not early:
        why.append("首封≥10:00" if ft else "首封时间缺")
    if not prem_ok:
        why.append(f"昨停溢价{premium_yesterday:+.1f}%<0")
    return False, "不够格:" + " · ".join(why)


def select_surge(
    candidates: list[dict[str, Any]],
    members: set[str],
    exclude: set[str],
    *,
    names: dict[str, str] | None = None,
    close_pos_min: float = SURGE_CLOSE_POS_MIN,
    cap: int = SURGE_MAX_PER_CLUSTER,
) -> list[dict[str, Any]]:
    """簇内未涨停强候选(DEC-234 A3)· 纯函数:候选行(已过涨幅下限)∩ 成员 − 涨停池,再过 MA20 与收盘位置.

    收盘位置 = (close − low) / (high − low),高低相等记 1.0;MA20 要满 20 根才判(不满 ⇒ 不进 · 判不出不算命中)。
    """
    out: list[dict[str, Any]] = []
    names = names or {}
    for c in candidates:
        code = str(c.get("code") or "")
        if not code or code not in members or code in exclude:
            continue
        close, ma20, nbar = _f(c.get("close")), _f(c.get("ma20")), int(c.get("nbar") or 0)
        high, low, pct = _f(c.get("high")), _f(c.get("low")), _f(c.get("pct"))
        if close is None or ma20 is None or nbar < 20 or close <= ma20 or pct is None:
            continue
        if high is not None and low is not None and high > low:
            pos = (close - low) / (high - low)
        else:
            pos = 1.0
        if pos < close_pos_min:
            continue
        out.append(
            {
                "code": code,
                "name": names.get(code, ""),
                "pct": round(pct, 2),
                "close_pos": round(pos, 2),
                "above_ma20_pct": round((close / ma20 - 1.0) * 100.0, 2),
            }
        )
    out.sort(key=lambda x: -x["pct"])
    return out[:cap]


def cluster_history_of(
    members: set[str], history_boards: dict[date, dict[str, int]], as_of: date
) -> list[dict[str, Any]]:
    """簇档案(DEC-234 B1)· 纯函数:近 HISTORY_TD 日逐日 簇内涨停家数 / 当日龙头(板数最高)· 只留 n_up ≥ 1 的日子."""
    out: list[dict[str, Any]] = []
    for d in sorted(history_boards):
        if d > as_of:
            continue
        ups = {c: b for c, b in history_boards[d].items() if c in members}
        if not ups:
            continue
        leader = max(ups, key=lambda c: (ups[c], c))
        out.append({"d": d.isoformat(), "n_up": len(ups), "leader": leader, "boards": ups[leader]})
    return out


def _rows(conn: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _hit_set(v: Any) -> set[str]:
    out: set[str] = set()
    for e in v or []:
        c = e.get("code") if isinstance(e, dict) else e
        if c:
            out.add(str(c))
    return out


def stitch_score(r: dict[str, Any], p: dict[str, Any]) -> tuple[int, float] | None:
    """DEC-289 P2 跨日缝合打分(纯函数):今日簇 `r` 与前一数据日簇 `p` 是不是同一条主线 ⇒ (档, 重叠比) 或 None.

    档 3 = 同龙头 · 档 2 = 换龙接棒(今日龙头是昨日成员)∧(同名 ∨ 共享 ≥ STITCH_MIN_SHARED)·
    档 1 = 成员重叠(小集合口径 ≥ RENAME_INHERIT_MIN_OVERLAP)∧ 共享 ≥ RENAME_SMALL_MIN_SHARED(#980 ③ · 2026-10-20)。名字只在档 2 作旁证,不再是前提。
    """
    mine = _hit_set(r.get("hit_codes"))
    theirs = _hit_set(p.get("hit_codes"))
    inter = len(mine & theirs)
    small = min(len(mine), len(theirs))
    ratio = inter / small if small else 0.0
    lead = str(r.get("leader_code") or "")
    if lead and lead == str(p.get("leader_code") or ""):
        return (3, ratio)
    same_name = (
        bool(str(r.get("cluster_name") or "").strip())
        and str(r.get("cluster_name") or "").strip() == str(p.get("cluster_name") or "").strip()
    )
    # 换龙接棒:今日龙头是昨日成员(10-09 固态电池:002866 断板 · 002733 接棒 · 昨日在簇)
    if lead and lead in theirs and (same_name or inter >= STITCH_MIN_SHARED):
        return (2, ratio)
    if small and ratio >= RENAME_INHERIT_MIN_OVERLAP and inter >= RENAME_SMALL_MIN_SHARED:
        return (1, ratio)
    return None


def rename_inherit_id(
    r: dict[str, Any], prev_rows: list[dict[str, Any]], taken: set[int]
) -> int | None:
    """换码续接(纯函数 · `#874` 起 · DEC-289 P2 去同名前提):前一数据日未被占的行里 `stitch_score` 最高者的 id."""
    best: tuple[tuple[int, float], int] | None = None
    for p in prev_rows:
        pid = p.get("cluster_id")
        if pid is None or int(pid) in taken:
            continue
        sc = stitch_score(r, p)
        if sc is not None and (best is None or sc > best[0]):
            best = (sc, int(pid))
    return best[1] if best else None


def assign_cluster_ids(
    rows: list[dict[str, Any]],
    *,
    prev_ids: dict[str, int],
    same_day_ids: dict[str, int],
    new_id: Any,
    prev_rows: list[dict[str, Any]] | None = None,
    latest_ids: dict[str, int] | None = None,
) -> dict[str, int]:
    """簇 id 分配(纯函数 · DEC-239 D3 选 A · 2026-09-25):同日已有 id → 前一数据日同 key 的 id → 换码续接 → `new_id()` 新值.

    同 `cluster_key` 继承优先,**不做键集 fallback**(第 2 批段一验证:键集继承真持续簇召回 96% 但 21~26% 新簇误继承;
   用户选 A 零误链)。🔴 `#874`(2026-10-11)起有**换码续接**;🔴 DEC-289 P2(2026-10-16)去掉「同名」前提 =
    跨日缝合(`stitch_score` · 同龙头 > 接棒 > 过半重叠且共享 ≥2 · 两簇抢同一 id 全局按分高者得)· `prev_rows` 不传 ⇒ 不做 · 旧行为。
    键集 fallback 仍不做(那是「任一成员重叠」的宽继承,21~26% 误继承)。就地写 `r["cluster_id"]`,返 {kept, inherited, renamed, new} 计数。
    """
    stats = {"kept": 0, "inherited": 0, "revived": 0, "renamed": 0, "new": 0}
    taken: set[int] = set()
    # 🔴 DEC-307 评审 M3(2026-10-26 夜):分三轮发号 —— ① 同日已有号 ② 前一数据日同键 ③ 最近一次同键(休眠后复出)——
    #   每轮都查有没有被占;连续在场的题材先拿自己昨天的号,休眠复出的题材不能抢走它(全库 #288 / #493 曾被多个键用过)
    left: list[dict[str, Any]] = []
    for r in rows:
        k = str(r["cluster_key"])
        cid = same_day_ids.get(k)
        if cid is not None and int(cid) not in taken:
            r["cluster_id"] = int(cid)
            stats["kept"] += 1
            taken.add(int(cid))
        else:
            left.append(r)
    left2: list[dict[str, Any]] = []
    for r in left:
        cid = prev_ids.get(str(r["cluster_key"]))
        if cid is not None and int(cid) not in taken:
            r["cluster_id"] = int(cid)
            stats["inherited"] += 1
            taken.add(int(cid))
        else:
            left2.append(r)
    pending: list[dict[str, Any]] = []
    for r in left2:
        cid = (latest_ids or {}).get(str(r["cluster_key"]))
        if cid is not None and int(cid) not in taken:
            r["cluster_id"] = int(cid)
            stats["revived"] += 1
            taken.add(int(cid))
        else:
            pending.append(r)
    # 🔴 #980 ③(2026-10-20用户拍板):昨日簇的龙头今天在**另一个**簇当龙头 ⇒ 那条线的延续已经找到(它自己的 id 由同 key 或
    #   同龙头带着),昨日这个 id 作废、不借给别的簇(10-16 低空 #493 龙头 603197 → 10-19 领飞行汽车 #502 · #493 被北汽新能源 2 家借走)
    leader_of: dict[str, int] = {}
    for idx, r in enumerate(rows):
        lc = str(r.get("leader_code") or "")
        if lc:
            leader_of.setdefault(lc, idx)
    row_index = {id(r): idx for idx, r in enumerate(rows)}
    # DEC-289 P2 · 两簇抢同一个昨日 id ⇒ 全局按分数从高到低分配(分高者得 · 另一个再找次优 · 都没有就开新号)
    pairs: list[tuple[tuple[int, float], int, int]] = []
    for i, r in enumerate(pending):
        for p in prev_rows or []:
            pid = p.get("cluster_id")
            if pid is None or int(pid) in taken:
                continue
            plc = str(p.get("leader_code") or "")
            if plc and plc in leader_of and leader_of[plc] != row_index[id(r)]:
                continue
            sc = stitch_score(r, p)
            if sc is not None:
                pairs.append((sc, i, int(pid)))
    pairs.sort(key=lambda x: (x[0], -x[1]), reverse=True)
    got: dict[int, int] = {}
    for _sc, i, pid in pairs:
        if i in got or pid in taken:
            continue
        got[i] = pid
        taken.add(pid)
    for i, r in enumerate(pending):
        if i in got:
            r["cluster_id"] = got[i]
            stats["renamed"] += 1
            continue
        r["cluster_id"] = int(new_id())
        stats["new"] += 1
    return stats


def assign_cluster_ids_db(conn: Any, d: date, rows: list[dict[str, Any]]) -> dict[str, int]:
    """读同日 / 前一数据日的 {cluster_key: cluster_id},缺的一次性向序列取够,再交给纯函数分配."""
    _prev_rows = _rows(conn, _SQL_PREV_DAY_IDS, {"d": d})
    prev = {str(r["cluster_key"]): int(r["cluster_id"]) for r in _prev_rows}
    # 🔴 DEC-307 C:题材键跨日不变 ⇒ 号跟「这个题材最近一次的号」走(不只看前一数据日 · 休眠后同词复出用回原号 · 第三轮才发)
    latest: dict[str, int] = {}
    _keys = sorted({str(r["cluster_key"]) for r in rows if str(r["cluster_key"]) not in prev})
    if _keys:
        for r in _rows(conn, _SQL_LATEST_KEY_IDS, {"d": d, "keys": _keys}):
            latest[str(r["cluster_key"])] = int(r["cluster_id"])
    same = {
        str(r["cluster_key"]): int(r["cluster_id"])
        for r in _rows(conn, _SQL_SAME_DAY_IDS, {"d": d})
    }
    # 评审 M3(a):号被占时会落到新号 ⇒ 按行数取够(序列多取几个无害 · 少取会让整晚建页抛 StopIteration)
    need = len(rows)
    pool = [int(r["v"]) for r in _rows(conn, _SQL_NEXT_IDS, {"n": need})] if need else []
    it = iter(pool)
    return assign_cluster_ids(
        rows,
        prev_ids=prev,
        same_day_ids=same,
        new_id=lambda: next(it),
        prev_rows=_prev_rows,
        latest_ids=latest,
    )


def backfill_cluster_ids(from_day: date, to_day: date) -> dict[str, Any]:
    """一次性:给存量行按同一规则补 `cluster_id`(只 UPDATE 这一列 · 不重算行 · 幂等:已有 id 的行保留).

    用法:`uv run python -m src.fetch.market_mainline_daily --backfill-ids --from 2026-09-15 --to 2026-09-24`。
    """
    total: dict[str, Any] = {"days": 0, "kept": 0, "inherited": 0, "new": 0}
    with db_session() as conn:
        days = [
            r["trade_date"]
            for r in _rows(
                conn,
                "SELECT DISTINCT trade_date FROM market_mainline_daily "
                "WHERE trade_date BETWEEN %(a)s AND %(b)s ORDER BY 1",
                {"a": from_day, "b": to_day},
            )
        ]
        prev: dict[str, int] = {}
        if days:
            prev = {
                str(r["cluster_key"]): int(r["cluster_id"])
                for r in _rows(conn, _SQL_PREV_DAY_IDS, {"d": days[0]})
            }
        cur = conn.cursor()
        for d in days:
            rows = _rows(
                conn,
                "SELECT id, cluster_key, cluster_id FROM market_mainline_daily "
                "WHERE trade_date = %(d)s ORDER BY rank",
                {"d": d},
            )
            same = {
                str(r["cluster_key"]): int(r["cluster_id"])
                for r in rows
                if r["cluster_id"] is not None
            }
            need = sum(
                1
                for r in rows
                if str(r["cluster_key"]) not in same and str(r["cluster_key"]) not in prev
            )
            pool = [int(r["v"]) for r in _rows(conn, _SQL_NEXT_IDS, {"n": need})] if need else []
            stats = assign_cluster_ids(
                rows, prev_ids=prev, same_day_ids=same, new_id=iter(pool).__next__
            )
            for r in rows:
                cur.execute(
                    "UPDATE market_mainline_daily SET cluster_id = %(cid)s WHERE id = %(id)s",
                    {"cid": r["cluster_id"], "id": r["id"]},
                )
            prev = {str(r["cluster_key"]): int(r["cluster_id"]) for r in rows}
            total["days"] += 1
            for k in ("kept", "inherited", "new"):
                total[k] += stats[k]
        conn.commit()
    logger.info(f"{TASK_ID} · backfill_cluster_ids {from_day}~{to_day}: {total}")
    return total


def _member_readings(
    conn: Any,
    as_of: date,
    top_rows: list[dict[str, Any]],
    by_code: dict[str, dict[str, Any]],
    surge: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """top 簇龙头 + 卡位票 + **簇内未涨停强候选**(`#725`)的成员读数(DEC-234 A2)· 六张表各一次批查 · 任一失败只缺那一格(留痕)."""
    plan: dict[str, list[tuple[str, str]]] = {}
    all_codes: set[str] = set()
    surge_names: dict[str, str] = {}
    for r in top_rows:
        seq: list[tuple[str, str]] = []
        ld = (r.get("leader") or {}).get("code")
        if ld:
            seq.append((str(ld), "龙头"))
        for role, key in (
            ("首板", "first_boards"),
            ("二板", "second_boards"),
            ("高位", "high_boards"),
        ):
            for c in r.get(key) or []:
                if all(str(c) != x[0] for x in seq):
                    seq.append((str(c), role))
        seq = seq[:READINGS_MAX_PER_CLUSTER]
        # `#725`:强候选另占 ≤ SURGE_READINGS_MAX 席(不挤掉卡位票 · 它们是第五点火源,六格 ③④ 要有备料才答得出)
        for x in (surge or {}).get(r["cluster_key"], [])[:SURGE_READINGS_MAX]:
            c = str(x.get("code") or "")
            if c and all(c != y[0] for y in seq):
                seq.append((c, "强候选"))
                if x.get("name"):
                    surge_names[c] = str(x["name"])
        plan[r["cluster_key"]] = seq
        all_codes.update(c for c, _ in seq)
    if not all_codes:
        return {}
    codes = sorted(all_codes)
    got: dict[str, dict[str, dict[str, Any]]] = {}
    for label, sql in (
        ("chips", _SQL_CHIPS),
        ("holders", _SQL_HOLDERS),
        ("main5", _SQL_MAIN5D),
        ("lhb", _SQL_LHB_FIRST_BUYER),
        ("news", _SQL_NEWS_3D),
        ("ann", _SQL_ANN_3D),
        ("rr", _SQL_RR_3D),
    ):
        try:
            with conn.transaction():
                rows = _rows(conn, sql, {"codes": codes, "d": as_of})
                if label == "lhb" and rows:
                    rows = _counted_first_buyers(conn, rows, codes, as_of)
        except Exception as e:  # noqa: BLE001 · 缺一格不缺整表
            logger.warning(
                f"{TASK_ID} · 成员读数 {label} 读取失败(该格留空)· {type(e).__name__}: {e!s:.100}"
            )
            rows = []
        bucket: dict[str, Any] = {}
        for row in rows:
            bucket[str(row["code"])] = row
        got[label] = bucket
    out: dict[str, list[dict[str, Any]]] = {}
    for key, seq in plan.items():
        items: list[dict[str, Any]] = []
        for code, role in seq:
            lim = by_code.get(code) or {}
            ch = got.get("chips", {}).get(code) or {}
            hs = got.get("holders", {}).get(code)
            m5 = got.get("main5", {}).get(code) or {}
            lh = got.get("lhb", {}).get(code) or {}
            _cw = _f(ch.get("chip_range_pct"))
            width = round(_cw * 100.0, 1) if _cw is not None else None
            ht = holders_trend(hs) if hs else {}
            hchg = round(ht["chg_pct"], 1) if ht.get("chg_pct") is not None else None
            hspan = (
                f"{ht['base_date']}→{ht['cur_date']}({ht.get('span_days')}d)"
                if ht.get("base_date") and ht.get("cur_date")
                else None
            )
            items.append(
                {
                    "code": code,
                    "name": lim.get("stock_name") or surge_names.get(code),
                    "role": role,
                    "boards": int(lim.get("limit_times") or 1)
                    if lim.get("limit_status") == "U"
                    else None,
                    "winner_rate": _f(ch.get("winner_rate")),
                    "chip_width_pct": width,
                    "holders_chg_pct": hchg,
                    "holders_span": hspan,
                    "main5_yi": round(float(m5["main5"]) / 1e8, 2)
                    if m5.get("main5") is not None
                    else None,
                    "main5_asof": str(m5["latest"]) if m5.get("latest") else None,
                    "main5_dc_days": int(m5.get("dc_n") or 0),
                    "lhb_first_buyer": lh.get("exalter"),
                    # 2026-11-06 · 首棒身份按派系名认(机构 / 股通/境外 / 游资·派系 / 量化 / 拉萨散户 / 普通营业部)·
                    #   取代问财营业部类型 `lhb_dept_type`(旧行仍带那个键 · 渲染兼容)
                    "lhb_first_buyer_identity": (
                        # rule:data.lhb_seat_identity_by_faction
                        identity_label(
                            seat_identity(lh.get("exalter"), lh.get("hm_name")), lh.get("hm_name")
                        )
                        if lh.get("exalter")
                        else None
                    ),
                    "news3d": int((got.get("news", {}).get(code) or {}).get("n") or 0),
                    "ann3d": int((got.get("ann", {}).get(code) or {}).get("n") or 0),
                    "rr3d": int((got.get("rr", {}).get(code) or {}).get("n") or 0),
                }
            )
        out[key] = items
    return out


def _surge_codes(
    conn: Any,
    as_of: date,
    top_rows: list[dict[str, Any]],
    cl_by_key: dict[str, Cluster],
    exclude: set[str],
) -> dict[str, list[dict[str, Any]]]:
    """top 簇的簇内未涨停强候选(DEC-234 A3)· 候选面一次批查(成员并集)· 再按簇切."""
    members_by_key: dict[str, set[str]] = {}
    union: set[str] = set()
    for r in top_rows:
        cl = cl_by_key.get(r["cluster_key"])
        mem = (cl.members if cl and cl.members else set(cl.hit)) if cl else set()
        members_by_key[r["cluster_key"]] = mem
        union |= mem
    union -= exclude
    if not union:
        return {}
    try:
        with conn.transaction():
            cands = _rows(
                conn,
                _SQL_SURGE_CANDIDATES,
                {"codes": sorted(union), "d": as_of, "min_pct": SURGE_MIN_PCT},
            )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"{TASK_ID} · 簇内强候选读取失败(该列留空)· {type(e).__name__}: {e!s:.100}")
        return {}
    names: dict[str, str] = {}
    cand_codes = sorted({str(c["code"]) for c in cands})
    if cand_codes:
        try:
            with conn.transaction():
                names = {
                    str(r["code"]): str(r["name"] or "")
                    for r in _rows(conn, _SQL_NAMES, {"codes": cand_codes})
                }
        except Exception as e:  # noqa: BLE001 · 名字缺只影响卡面
            logger.warning(f"{TASK_ID} · 股票名读取失败 · {type(e).__name__}: {e!s:.100}")
    return {
        key: select_surge(cands, mem, exclude, names=names) for key, mem in members_by_key.items()
    }


# ── 🔴 DEC-257 方案 2 · 同波龙头(同波认龙头 · 派发 DEC-307 起按题材行判 · 模块头「怎么认龙头」)──────────────────────────

#: 概念簇行 `hit_codes[]` 上的同波读数键:它领的同波簇名次(不是 top 同波簇的龙头 = null)。
#: 🔴 **键缺 = 这班没有同波读数**(旧行 / 写方同波那一步挂了)⇒ 读方退回本行龙头(旧口径),而不是「本簇没有同波龙头」
WAVE_RANK_KEY = "wave_rank"
#: 同波龙头那一项再带它领的同波簇 key(`reason:<词>` · 跨日可对照)
WAVE_KEY_KEY = "wave_key"
#: 🔴 DEC-306 一票一源(模块头同名节 · 键名沿用 M-1 时代):`hit_codes[]` 项上「这只票不归本线、在本行只是挂名」的键 + 它归属的线名
MEMBER_ONLY_KEY = "member_only"
LEADS_KEY = "leads_cluster"
#: 行 `labels` 里的龙头归属标前缀(DEC-306 · 库行读方据它知道这行的龙头按归属换过人 / 空出 · 常量名沿用 M-1 时代)
LEADER_DEDUPE_LABEL = "龙头按归属"
#: 同波簇(`wave[]` 项)上的归属读数(`repoint_wave_to_home` 写 · 归属算不出时缺键):成员归属线分布 [[线名, 家数] …](多→少)
#: 与印出来的名字(成员过半归同一条线 ⇒ 那条线;没有过半 ⇒ `WAVE_MIXED_NAME`;过半的是「无线」⇒ None,退回原因高频词)。
#: 🔴 2026-10-28 #1021 ③:同波簇原本只按「成员原因里出现最多的词」起名,一个挂在多只不同题材票原因末尾的标签词(10-27「“羊”字辈」
#:    5/8 · 归属 机器人 4 / 汽车零部件 2 / 休闲食品 1 / “羊”字辈 1)就成了簇名 ⇒ 摘要印成「“羊”字辈 波 → 000678」,研判场归属席当夜手工拆。
#:    簇的连法与 key(`reason:<词>`)不动 —— 改的是给人读的名字:跟一票一源(DEC-306)同一份归属。
WAVE_HOME_MIX_KEY = "home_mix"
WAVE_HOME_NAME_KEY = "home_name"
WAVE_MIXED_NAME = "成员归属各异"
_WAVE_NO_LINE = "无线"


def _span_hhmm(fts: list[str]) -> str | None:
    """首封时间列(HHMMSS · 已按时间排)→ 「HH:MM–HH:MM」;空 ⇒ None."""
    if not fts:
        return None
    a, b = fts[0], fts[-1]
    return f"{a[:2]}:{a[2:4]}–{b[:2]}:{b[2:4]}"


def wave_leader_pool(cluster_key: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同波龙头的候选池(纯函数 · 2026-11-12):词簇只在**涨停原因含这个簇锚词**(`anchor_hit` · 与连边同一口径)的成员里选;
    锚词成员里没有真涨停(U)或这是概念兜底簇(没有锚词)⇒ 退回全簇.

    病(研判场 11-08 夜首见 · 11-06 数据日):「“东方”」波 6 只里 603381 永臻(原因「光伏+电池铝箔+…」· 4 板)经共享词「光伏」
    桥接进簇,`leader_of` 按连板选中它 ⇒ 同波龙头 = 一只原因里根本没有「“东方”」的光伏票;`court_prerank` 的「龙头」档读这个值。
    """
    a = anchor_of(cluster_key)
    if not a:
        return rows
    anchored = [r for r in rows if anchor_hit(a, r.get("reason"))]
    return anchored if any(r.get("limit_status") == "U" for r in anchored) else rows


def wave_leaders_of(
    day_rows: list[dict[str, Any]],
    concept_rows: list[dict[str, Any]],
    *,
    top_n: int = TOP_N,
    wave_minutes: float = WAVE_MINUTES,
    clusters: list[Cluster] | None = None,
) -> list[dict[str, Any]]:
    """同波龙头(纯函数 · DEC-257 方案 2):同一份涨停池按同波切簇(`build_clusters(mode="wave")`),前 `top_n` 簇各取龙头.

    `clusters` 给了(W1-F F.1 · 调用方已按 `mode="wave"` 切过一遍并拿它算 `wave_membership`)⇒ 不再切第二遍。

    簇排序 / 龙头判据与主线表同一把尺(`_cluster_sort_key` 家数 → 连板 → 密度;`leader_of` 连板 → 首封 → 封单/流通)——
    即 `returns_eval.md` 里 NEW 的「龙头」人群(t1 超额比概念龙头 +0.60% · 95%CI [+0.18%, +1.02%])。
    `path` = `wave`(同波连通分量)/ `concept`(wave 模式下首封时间 / 题材词缺失的票走概念兜底成的簇 · 如实标)。
    返 [{rank, wave_key, wave_name, path, leader_code, leader_name, leader_boards, leader_first_time, hit_n,
    first_time_span, members}](按 rank · members = 簇内涨停票 · 强度序)。
    """
    by_code = {str(r["code"]): r for r in day_rows}
    if clusters is None:
        clusters, _broad = build_clusters(
            day_rows, concept_rows, mode="wave", wave_minutes=wave_minutes
        )
    out: list[dict[str, Any]] = []
    for rank, cl in enumerate(clusters[:top_n], start=1):
        ld = leader_of(wave_leader_pool(cl.key, [by_code[c] for c in cl.hit]))
        if not ld:
            continue  # 簇 hit 全是 U ⇒ 不会发生;防御
        fts = sorted(
            re.sub(r"\D", "", str(by_code[c].get("first_time"))).zfill(6)
            for c in cl.hit
            if trading_minutes(by_code[c].get("first_time")) is not None
        )
        on_wave = all(
            trading_minutes(by_code[c].get("first_time")) is not None
            and theme_keys(by_code[c].get("reason"))
            for c in cl.hit
        )
        out.append(
            {
                "rank": rank,
                "wave_key": cl.key,
                "wave_name": cl.name,
                "path": "wave" if on_wave else "concept",
                "leader_code": ld["code"],
                "leader_name": ld["name"],
                "leader_boards": ld["boards"],
                "leader_first_time": ld["first_time"],
                "hit_n": len(cl.hit),
                "first_time_span": _span_hhmm(fts),
                "members": list(cl.hit),
            }
        )
    return out


def annotate_wave_leaders(rows: list[dict[str, Any]], wave: list[dict[str, Any]] | None) -> None:
    """把同波龙头读数写进概念簇行(就地 · 纯函数 · DEC-257 方案 2).

    - `wave is None`(这班同波那一步没算出来)⇒ `hit_codes` 一个键都不加(读方据「键缺」退回概念龙头),行上 `wave_leader` = None;
    - 否则 `hit_codes` **每一项**加 `wave_rank`(它领的同波簇名次 · 不是 top 同波簇龙头 = null),同波龙头项再加 `wave_key`;
      行上 `wave_leader` = **本簇内的同波龙头**(该行 `wave_rank` 最小的那只 · 无 = None · 只进内存行与摘要行,主表无此列);
    - `wave` 每项回填 `concept_rank` / `concept_key` / `concept_name` = 它所在排名最前的概念簇(不在主线页任何一行 = None)。
    同一只票领两个同波簇(只可能出在概念兜底簇之间)⇒ 取名次靠前的那个。
    """
    if wave is None:
        for r in rows:
            r["wave_leader"] = None
        return
    best: dict[str, dict[str, Any]] = {}
    for w in wave:
        w["concept_rank"] = w["concept_key"] = w["concept_name"] = None
        c = str(w["leader_code"])
        if c not in best or int(w["rank"]) < int(best[c]["rank"]):
            best[c] = w
    for r in sorted(rows, key=lambda x: int(x.get("rank") or 10**6)):
        top: dict[str, Any] | None = None
        for e in r.get("hit_codes") or []:
            if not isinstance(e, dict):
                continue
            c = str(e.get("code") or "")
            w0 = best.get(c)
            e[WAVE_RANK_KEY] = int(w0["rank"]) if w0 else None
            if not w0:
                continue
            e[WAVE_KEY_KEY] = str(w0["wave_key"])
            if top is None or int(w0["rank"]) < int(top["wave_rank"]):
                top = {
                    "code": c,
                    "name": e.get("name"),
                    "boards": e.get("boards"),
                    "wave_rank": int(w0["rank"]),
                    "wave_key": str(w0["wave_key"]),
                    "wave_name": w0.get("wave_name"),
                }
            for w in wave:
                if str(w["leader_code"]) == c and w["concept_rank"] is None:
                    w["concept_rank"] = int(r["rank"])
                    w["concept_key"] = r.get("cluster_key")
                    w["concept_name"] = r.get("cluster_name")
        r["wave_leader"] = top


def wave_membership(clusters: list[Cluster]) -> dict[str, frozenset[str]]:
    """同波切簇结果 → {码: 它所在同波簇的涨停成员集}(纯函数 · W1-F F.1 归属簇判据 ② 用)· 全部簇,不截 top."""
    out: dict[str, frozenset[str]] = {}
    for cl in clusters:
        mem = frozenset(str(c) for c in cl.hit)
        for c in mem:
            out.setdefault(c, mem)
    return out


def _hit_codes(row: dict[str, Any]) -> list[str]:
    """一行的 `hit_codes[].code`(保序 · 纯函数)."""
    return [
        str(e.get("code"))
        for e in row.get("hit_codes") or []
        if isinstance(e, dict) and e.get("code")
    ]


def _reason_hit(row: dict[str, Any], reason: Any) -> bool:
    """票的涨停原因是否命中这一行的簇名 / 别名〔概念:…〕/ 词簇锚词(DEC-273 Q1「按涨停原因归簇」同一把尺 · 纯函数)."""
    anchor = anchor_of(str(row.get("cluster_key") or ""))
    if anchor:
        return anchor_hit(anchor, reason)
    names = [str(row.get("cluster_name") or ""), str(row.get("alias") or "")]
    for lab in row.get("labels") or []:
        t = str(lab or "")
        if t.startswith("概念:"):
            names.append(t[len("概念:") :])
    return any(_name_in_reason(n, reason) for n in names if n)


#: 按原因归来、不在本行概念成员里的涨停票在 `hit_codes[]` 项上的标(DEC-306 · #1014)
BY_REASON_KEY = "by_reason"


def attach_home_members(
    rows: list[dict[str, Any]], homes: dict[str, Any], by_code: dict[str, dict[str, Any]]
) -> int:
    """归属线的成员名单补上**按原因归来**的票(就地改 `rows` · 纯函数 · DEC-306 · 台账 #1014)· 返补进的只次.

    病(#1014 · 10-23):词簇并进概念行时只加标签不加成员 ⇒ 603278(六连板 · 原因「人形机器人」· 不在机器人概念成员表)
    不在任何一行的 `hit_codes` / `high_boards` 里 ⇒ 主线页高标、预裁挂线、同花顺「主线龙头」板块全漏它。
    归这条线的当日涨停(U)补进 `hit_codes`(带 `by_reason`)与 首板 / 二板 / 高位板 名单;炸板(Z)补进 `blowup_codes`。
    🔴 DEC-307 起生产页是题材行(行本身就按归属算 · 本函数只在题材页失败退回概念切簇页时跑);退回页上的概念热度读数不重算。
    """
    by_key = {str(r.get("cluster_key") or ""): r for r in rows}
    n = 0
    for c, lr in sorted(by_code.items()):
        h = homes.get(str(c))
        r = by_key.get(h.cluster_key) if h is not None and h.cluster_key else None
        if r is None:
            continue
        listed = set(_hit_codes(r)) | {str(x) for x in r.get("blowup_codes") or []}
        if str(c) in listed:
            continue
        st = lr.get("limit_status")
        if st == "U":
            b = int(lr.get("limit_times") or 1)
            r.setdefault("hit_codes", []).append(
                {"code": str(c), "name": lr.get("stock_name"), "boards": b, BY_REASON_KEY: True}
            )
            key = "first_boards" if b == 1 else ("second_boards" if b == 2 else "high_boards")
            r.setdefault(key, []).append(str(c))
            n += 1
        elif st == "Z":
            r.setdefault("blowup_codes", []).append(str(c))
            n += 1
    return n


def repoint_wave_to_home(
    rows: list[dict[str, Any]], homes: dict[str, Any], wave: list[dict[str, Any]] | None
) -> None:
    """同波龙头读数指向它的**归属线**(就地 · 纯函数 · DEC-306):`wave[]` 的 concept_rank / key / name 改指归属线;行 `wave_leader` 重算
    (`row_wave_leader` 跳过 `member_only` ⇒ 只在归属线那一行印)。在 `annotate_wave_leaders` 之后调。"""
    by_key = {str(r.get("cluster_key") or ""): r for r in rows}
    for w in wave or []:
        h = homes.get(str(w.get("leader_code") or ""))
        home_row = by_key.get(h.cluster_key) if h is not None and h.cluster_key else None
        w["concept_rank"] = (int(home_row.get("rank") or 0) or None) if home_row else None
        w["concept_key"] = home_row.get("cluster_key") if home_row else None
        w["concept_name"] = home_row.get("cluster_name") if home_row else None
        annotate_wave_home_mix(w, homes)
    for r in rows:
        known, wl = row_wave_leader(r)
        r["wave_leader"] = wl if known else None


def annotate_wave_home_mix(w: dict[str, Any], homes: Mapping[str, Any]) -> None:
    """一个同波簇写归属读数(就地 · 纯函数 · `WAVE_HOME_MIX_KEY` / `WAVE_HOME_NAME_KEY` 头注)· 成员空 ⇒ 不写键."""
    labels = []
    for c in w.get("members") or []:
        h = homes.get(str(c))
        labels.append(
            str(h.cluster_name or h.cluster_key)
            if h is not None and h.cluster_key
            else _WAVE_NO_LINE
        )
    if not labels:
        return
    mix = Counter(labels).most_common()  # 同数按成员强度序里先出现的(Counter 保插入序)
    w[WAVE_HOME_MIX_KEY] = [[k, n] for k, n in mix]
    top, n_top = mix[0]
    if n_top * 2 < len(labels):
        w[WAVE_HOME_NAME_KEY] = WAVE_MIXED_NAME
    else:
        w[WAVE_HOME_NAME_KEY] = None if top == _WAVE_NO_LINE else top


def wave_display_name(w: Mapping[str, Any]) -> str:
    """同波簇给人读的名字:归属读数在 ⇒ `WAVE_HOME_NAME_KEY`(过半归属线 / 成员归属各异);否则原因高频词 `wave_name`(旧名)."""
    return str(w.get(WAVE_HOME_NAME_KEY) or w.get("wave_name") or "?")


def apply_home_leaders(
    rows: list[dict[str, Any]],
    homes: dict[str, Any],
    by_code: dict[str, dict[str, Any]],
    *,
    wave: list[dict[str, Any]] | None = None,
    overlap: dict[str, set[str]] | None = None,
) -> dict[str, Any]:
    """一票一源(🔴 DEC-306 · 就地改 `rows` · 纯函数):每条线的龙头改成**归这条线的当日真涨停票**里的龙头,每只票标归属.

    `homes` = `home_line.load_homes` 的结果(同一数据日 · 读方用同一个函数复算出同一份)· `by_code` = 当日涨停池(U ∪ Z)。
    写回:行 `leader`(None = 一只归属涨停票都没有)· 换了人 / 空出的行 `labels` 加 `LEADER_DEDUPE_LABEL` 标与「归属 N 家 · 挂名 M 家」;
    `leader.basis` 前缀「归属龙头(原龙头 … 归「X」/ 无线)」;`hit_codes[]` 每项 `home` / `home_name`,不归本线的加
    `member_only` / `leads_cluster`;`research_overlap` 按新龙头重算(`overlap` 给了才算);`wave[]` 的
    `concept_rank / concept_key / concept_name` 改指同波龙头的归属线;行 `wave_leader` 重算。返统计(键名与 M-1 时代兼容)。
    """
    from collections import Counter as _Counter

    from src.fetch.home_line import HOME_KEY, HOME_NAME_KEY

    order = sorted(rows, key=lambda r: int(r.get("rank") or 10**6))
    by_key = {str(r.get("cluster_key") or ""): r for r in order}
    home_ups: dict[str, list[dict[str, Any]]] = {}
    for c, lr in by_code.items():
        h = homes.get(str(c))
        if h is not None and h.cluster_key in by_key and lr.get("limit_status") == "U":
            home_ups.setdefault(h.cluster_key, []).append(lr)

    def _where(code: str | None) -> str:
        h = homes.get(str(code)) if code else None
        return str(h.cluster_name or h.cluster_key) if h is not None and h.cluster_key else "无线"

    reassigned = vacated = 0
    moved: list[dict[str, Any]] = []
    for r in order:
        ck = str(r.get("cluster_key") or "")
        hit = _hit_codes(r)
        old_code = (r.get("leader") or {}).get("code")
        new = leader_of(home_ups.get(ck, []))
        new_code = str(new["code"]) if new else None
        n_home = len(home_ups.get(ck, []))
        n_tagged = sum(1 for c in hit if (homes.get(c) is None or homes[c].cluster_key != ck))
        if new_code != (str(old_code) if old_code else None):
            where = _where(old_code)
            if new is None:
                vacated += 1
                r["leader"] = None
                r["labels"] = list(r.get("labels") or []) + [
                    f"{LEADER_DEDUPE_LABEL}:原龙头 {old_code} 归「{where}」· 本线没有归属的涨停票"
                ]
            else:
                reassigned += 1
                by_reason = any(
                    isinstance(e, dict) and str(e.get("code")) == new_code and e.get(BY_REASON_KEY)
                    for e in r.get("hit_codes") or []
                )
                outside = (
                    " · 不在本概念成员里(按原因归来)" if (by_reason or new_code not in hit) else ""
                )
                new["basis"] = (
                    f"归属龙头(原龙头 {old_code} 归「{where}」){outside} · {new.get('basis') or ''}"
                )
                r["leader"] = new
                r["labels"] = list(r.get("labels") or []) + [
                    f"{LEADER_DEDUPE_LABEL}:原龙头 {old_code} 归「{where}」"
                ]
            moved.append(
                {
                    "rank": r.get("rank"),
                    "cluster_name": r.get("cluster_name"),
                    "old_leader": old_code,
                    "new_leader": new_code,
                    "home_cluster": where,
                }
            )
            if overlap is not None:
                dirs: Counter[str] = Counter()
                for c in hit:
                    for k in overlap.get(c, ()):
                        dirs[k] += 1
                r["research_overlap"] = sorted(
                    k
                    for k, n in dirs.items()
                    if n >= 2 or (new_code and k in overlap.get(new_code, ()))
                )
        r["labels"] = list(r.get("labels") or []) + [f"归属 {n_home} 家 · 挂名 {n_tagged} 家"]
        for e in r.get("hit_codes") or []:
            if not isinstance(e, dict):
                continue
            h = homes.get(str(e.get("code") or ""))
            e[HOME_KEY] = h.cluster_key if h is not None else None
            e[HOME_NAME_KEY] = h.cluster_name if h is not None and h.cluster_key else None
            if h is None or h.cluster_key != ck:
                e[MEMBER_ONLY_KEY] = True
                e[LEADS_KEY] = _where(str(e.get("code") or ""))
            else:
                e.pop(MEMBER_ONLY_KEY, None)
                e.pop(LEADS_KEY, None)
    if wave is not None:
        repoint_wave_to_home(rows, homes, wave)
    return {
        "conflicts": [],
        "reassigned": reassigned,
        "vacated": vacated,
        "wave_moved": 0,
        "moved": moved,
        "basis": dict(_Counter(h.basis for h in homes.values())),
    }


def row_wave_leader(row: dict[str, Any]) -> tuple[bool, dict[str, Any] | None]:
    """一条主线行(库行 / 内存行)的「本簇内的同波龙头」· 返 (这行有没有同波读数, 龙头项 | None)(纯函数).

    有没有 = `hit_codes` 任一项带 `WAVE_RANK_KEY` 键;龙头项 = 该键非空且最小的那只 {code, name, boards, wave_rank, wave_key}。
    W1-F F.1:带 `MEMBER_ONLY_KEY` 的项(这只票是别簇的龙头)不算 —— 同波龙头只在归属簇那一行印;旧库行没有该键,读法不变。
    """
    known = False
    best: dict[str, Any] | None = None
    for e in row.get("hit_codes") or []:
        if not isinstance(e, dict) or WAVE_RANK_KEY not in e:
            continue
        known = True
        wr = e.get(WAVE_RANK_KEY)
        if wr is None or e.get(MEMBER_ONLY_KEY):
            continue
        if best is None or int(wr) < int(best[WAVE_RANK_KEY]):
            best = e
    if best is None:
        return known, None
    return known, {
        "code": str(best.get("code") or ""),
        "name": best.get("name"),
        "boards": best.get("boards"),
        "wave_rank": int(best[WAVE_RANK_KEY]),
        "wave_key": best.get(WAVE_KEY_KEY),
    }


#: 摘要行里的同波龙头全量(DEC-257 方案 2 · 同一数据日取最新一班)· 读方 = 预裁候选面(簇外同波龙头上桌)/
#: 证据包主线页清单行 / 证据包 F0 第十源 —— 三处共用这一条,不各写一份
SQL_WAVE_LEADERS = (
    "SELECT data_layer->'wave_leaders' AS w FROM intraday_analysis "
    "WHERE task_id = 'market_mainline_daily' AND date = %(d)s ORDER BY id DESC LIMIT 1"
)


def load_wave_leaders(conn: Any, d: date) -> list[dict[str, Any]] | None:
    """数据日 `d` 的同波龙头全量(摘要行 `data_layer.wave_leaders`)· 行缺 / 值为 null ⇒ None(= 这班没有同波读数).

    None 与 `[]` 语义不同:`[]` = 算了但当日没有 ≥2 家的同波簇;None = 没算 / 摘要行没落 ⇒ 读方如实印「读数缺」。
    """
    row = conn.execute(SQL_WAVE_LEADERS, {"d": d}).fetchone()
    if row is None:
        return None
    w = row.get("w") if isinstance(row, dict) else row[0]
    return [x for x in w if isinstance(x, dict)] if isinstance(w, list) else None


def outside_concept_wave_leaders(wave: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """不在主线页任何一行的同波龙头(纯函数)· `annotate_wave_leaders` 回填的 `concept_rank` 为 None 的那些.

    🔴 2026-09-29用户拍板(略):它们照样作为「市场主线龙头(同波)」进候选面第一项 —— 回测里
    「同波龙头 t1 比概念龙头 +0.60%」那群票本来就含它们(30 日 143 只次里 17 只次 · 09-24 海峡两岸龙头 600802 即此),
    不放上去,实际上桌的人群就和回测的人群对不上。它们没有簇读数(段位 / 派发 / 高潮通道都不适用)。
    """
    return [w for w in wave or () if w.get("leader_code") and w.get("concept_rank") is None]


def wave_leader_map(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]] | None:
    """一天的主线行 → {同波龙头码: {wave_rank, wave_key}}(纯函数)· 任何一行都没有同波读数键 ⇒ None(读方退回本行龙头)."""
    known = False
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        for e in r.get("hit_codes") or []:
            if not isinstance(e, dict) or WAVE_RANK_KEY not in e:
                continue
            known = True
            wr = e.get(WAVE_RANK_KEY)
            c = str(e.get("code") or "")
            if wr is None or not c:
                continue
            if c not in out or int(wr) < int(out[c]["wave_rank"]):
                out[c] = {"wave_rank": int(wr), "wave_key": e.get(WAVE_KEY_KEY)}
    return out if known else None


#: 🔴 DEC-307 · 「包装概念」一段:成员原因各异的概念当日至少几只涨停才印(= `MIN_TOKEN_CLUSTER` · 与词簇成簇同一个下限)
PACKAGE_MIN_UP = MIN_TOKEN_CLUSTER
#: 「包装概念」最多印几个
PACKAGE_LIST_MAX = 6


def load_theme_packages(conn: Any, d: date) -> list[dict[str, Any]] | None:
    """数据日 `d` 的包装概念(摘要行 `data_layer.leader_dedupe.packages` · DEC-307)· 行缺 / 不是题材页 ⇒ None."""
    row = conn.execute(
        "SELECT data_layer->'leader_dedupe'->'packages' AS p FROM intraday_analysis "
        "WHERE task_id = 'market_mainline_daily' AND date = %(d)s ORDER BY id DESC LIMIT 1",
        {"d": d},
    ).fetchone()
    if row is None:
        return None
    p = row.get("p") if isinstance(row, dict) else row[0]
    return [x for x in p if isinstance(x, dict)] if isinstance(p, list) else None


def _theme_vocab(codes: list[str], by_code: dict[str, dict[str, Any]], word: str) -> list[str]:
    """题材行的原因词表(纯函数 · `home_line.row_vocab` 读):归属涨停票里 ≥2 只共同写的题材词(题材词 / 族内词除外 · 前 4 个)."""
    cnt: Counter[str] = Counter()
    for c in codes:
        for t in reason_tokens((by_code.get(c) or {}).get("reason")):
            if t != word and normalize_reason_token(t) != word and token_kind(t) != "non_theme":
                cnt[t] += 1
    return [t for t, n in cnt.most_common(4) if n >= 2]


# rule:line.theme_is_the_line
def _theme_rows(
    conn: Any,
    as_of: date,
    by_code: dict[str, dict[str, Any]],
    clusters: list[Cluster],
    *,
    concept_rows: list[dict[str, Any]] | None = None,
    history: dict[date, set[str]],
    history_boards: dict[date, dict[str, int]],
    day_reasons: dict[date, dict[str, Any]],
    yesterday: date | None,
    pct_today: dict[str, float],
    mkt_prem: float | None,
    mkt_sd: float | None,
    overlap: dict[str, set[str]],
) -> tuple[
    list[dict[str, Any]],
    dict[str, Any],
    dict[str, Cluster],
    dict[str, dict[date, dict[str, int]]],
    dict[str, Any],
]:
    """🔴 DEC-307 题材 = 线:主线页一行 = 一个题材当天的样子(模块 `market_theme` 头 · 设计稿 §4).

    ① 当日切簇(概念簇 + 词簇)按题材键归并成候选题材 ∪ 近 `THEME_DORMANT_TD` 个数据日在场的题材 ⇒ ② 一票一源认线
    (`home_line.load_homes` · 可归的线 = 候选题材 ∪ 强概念〔已换成题材键〕)⇒ ③ 每个题材的家数 / 炸板 / 最高板 / 龙头 / 第几天 / 峰值 /
    昨停溢价 / 相位全按**归属这个题材的票**算(历史日按那天的原因逐词对题材 · `market_theme.day_theme_sets`)。
    上一数据日这条线够线状态判至少一类(封板 ≥ `LINE_BREADTH_MIN_PREV` 家可判广度 · 最高 ≥ `LINE_HEIGHT_MIN_PREV_BOARD` 板可判高度)
    的题材,当天即使一家都没封也留行(DEC-312 线状态要在今天这一行上判待分流 · 2026-10-30 撤原「龙头 ≥2 板」:
    那是 R3 断板读数的门槛,第一天的线〔全是首板〕次日死掉时整行消失 · 10-28 PCB #737 封 4 家 → 10-29 跌停 6 只却没有行)。
    返 (行, 归属, {键: Cluster}〔强候选候选面 / 簇档案〕, {键: 逐日板数}, 统计)。"""
    from src.fetch import market_theme as mt
    from src.fetch.home_line import HOME_KEY, HOME_NAME_KEY, line_rows, load_homes

    ups = {c for c, r in by_code.items() if r.get("limit_status") == "U"}
    zs = {c for c, r in by_code.items() if r.get("limit_status") == "Z"}
    tokens = token_clusters_of(by_code, ups, zs)
    raw_concepts = concept_theme_clusters(by_code, ups, zs, concept_rows or [])
    recent, prev_leaders = mt.recent_themes(conn, as_of)
    cands = mt.theme_candidates(list(clusters) + raw_concepts, tokens, recent, by_code)
    cand_by_key = {str(c["cluster_key"]): c for c in cands}
    universe = set(by_code)

    def _carry(k: str) -> bool:
        return carry_line(prev_leaders.get(k))

    def _attribute(
        rows_in: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], dict[str, list[str]], dict[str, list[str]]]:
        hm = load_homes(conn, rows_in, universe, as_of)
        au: dict[str, list[str]] = defaultdict(list)
        az: dict[str, list[str]] = defaultdict(list)
        for code in sorted(by_code, key=lambda x: strength_key(by_code[x])):
            h = hm.get(code)
            if h is None or not h.cluster_key:
                continue
            st = by_code[code].get("limit_status")
            if st == "U":
                au[h.cluster_key].append(code)
            elif st == "Z":
                az[h.cluster_key].append(code)
        return hm, au, az

    def _adopt_strong(rows_in: list[dict[str, Any]]) -> None:
        # 强概念(`line_rows` 已换成题材键)认到的票 ⇒ 那个题材也是候选(读方认线同样会并进强概念)
        for lr in line_rows(conn, rows_in, as_of):
            k = str(lr.get("cluster_key") or "")
            if k and k not in cand_by_key:
                _cc = str(lr.get("concept_code") or "")
                extra = {
                    **lr,
                    # 概念码进标签(落库后读方的行没有 `concept_code` 字段 · 主驱动按码认线要读得到同一份)
                    "labels": list(lr.get("labels") or [])
                    + ([mt.CONCEPT_CODES_LABEL + _cc] if _cc else []),
                    "_members": set(),
                    "_hits": [],
                    "_blowups": [],
                    "_packages": [],
                    "_family": [],
                    "_aliases": [],
                    "_codes": [_cc] if _cc else [],
                    "_recent": False,
                }
                cands.append(extra)
                cand_by_key[k] = extra

    def _stored_form(keep: list[dict[str, Any]], au: dict[str, list[str]]) -> list[dict[str, Any]]:
        # 落库后读方认线读到的样子:只有上页的题材 · 认线标签与候选同一份 · n_up = 归属家数(`_rank_key` 平手键)
        return [
            {
                "cluster_key": str(c["cluster_key"]),
                "cluster_name": c.get("cluster_name"),
                "cluster_id": None,
                "labels": list(c.get("labels") or []),
                "n_up": len(au.get(str(c["cluster_key"]), [])),
            }
            for c in keep
        ]

    # 🔴 评审 H1(2026-10-26 夜):**建页认线 = 读方认线**(DEC-306「一把尺子在每个读它的地方算出同一个数」)——
    #   第一遍在全部候选上认;之后只在「会落库的题材 · 落库同一份标签 · 归属家数作平手键」上重认,直到上页集合与家数不再变
    #   (读方读的就是这一份 ⇒ 页上家数 / 龙头与预裁 / 写口 / 夜闸 / 次日快核算出的成员逐只相同)
    _adopt_strong(cands)
    homes, att_u, att_z = _attribute(cands)
    rows_in: list[dict[str, Any]] = cands
    sig_prev: tuple[Any, ...] | None = None
    parity_rounds = 0
    for _round in range(1, 7):
        parity_rounds = _round
        if any(k not in cand_by_key for k in (*att_u, *att_z)):
            _adopt_strong(rows_in)  # 上一遍认到了候选里没有的强概念题材(候选少了之后它不再被遮住)
        keep = [
            c
            for c in cands
            if att_u.get(str(c["cluster_key"]))
            or att_z.get(str(c["cluster_key"]))
            or _carry(str(c["cluster_key"]))
        ]
        form = _stored_form(keep, att_u)
        sig = tuple(sorted((r["cluster_key"], r["n_up"]) for r in form))
        if sig == sig_prev:
            break  # 这一份归属就是在「会落库的这一份行」上认出来的 ⇒ 读方读库认线得到同一份
        homes, att_u, att_z = _attribute(form)
        rows_in = form
        sig_prev = sig
    else:
        logger.warning(
            f"{TASK_ID} · 题材认线 6 遍未收敛(按最后一遍落库 · 建页与读方可能有个别票不同)"
        )
    basis_n: dict[str, Counter[str]] = defaultdict(Counter)
    for code, h in homes.items():
        if h is not None and h.cluster_key and code in by_code:
            basis_n[h.cluster_key][str(h.basis)] += 1
    hist_days = {d: m for d, m in day_reasons.items() if d != as_of}
    day_sets = mt.day_theme_sets(hist_days, cands)
    rows: list[dict[str, Any]] = []
    cl_by_key: dict[str, Cluster] = {}
    boards_by_key: dict[str, dict[date, dict[str, int]]] = {}
    for cand in cands:
        k = str(cand["cluster_key"])
        hit = att_u.get(k, [])
        blow = att_z.get(k, [])
        if not hit and not blow and not _carry(k):
            continue
        word = anchor_of(k) or k
        per_all: dict[date, set[str]] = {
            d: set((day_sets.get(d) or {}).get(k, set())) for d in history_boards
        }
        per_all[as_of] = set(hit)
        per_15 = {d: per_all.get(d, set()) for d in history}
        per_15[as_of] = set(hit)
        members = set().union(*per_all.values()) | set(blow)
        boards_by_key[k] = {
            d: {x: b for x, b in m.items() if x in per_all.get(d, set())}
            for d, m in history_boards.items()
        }
        streak, in_win, peak = streak_and_peak(members, per_15, as_of, peak_in_streak=True)
        prem, prem_n = premium_stats(
            members, per_15.get(yesterday, set()) if yesterday else set(), pct_today
        )
        prem_sig = premium_negative_significant(prem, prem_n, mkt_prem, mkt_sd)
        boards = [int(by_code[x].get("limit_times") or 1) for x in hit]
        n_up, n_z = len(hit), len(blow)
        z_rate = round(n_z / (n_up + n_z), 4) if (n_up + n_z) else None
        phase, basis = phase_reading(
            streak_days=streak,
            n_up=n_up,
            peak_up=peak,
            max_board=max(boards, default=None),
            blowup_rate=z_rate,
            premium_yesterday=prem,
            premium_negative_sig=prem_sig,
            premium_n=prem_n,
            market_premium=mkt_prem,
            blowup_denom=n_up + n_z,
            n_high=sum(1 for b_ in boards if b_ >= PHASE_CLIMAX_MIN_BOARD),
        )
        _prior = prior_wave_days(members, per_15, as_of, streak)
        if _prior:
            basis += (
                f" · ⚠️ 非首波读数:本题材 {LOOKBACK_TD} 日窗内另有 {len(_prior)} 天 ≥{MIN_CLUSTER_UP} 只涨停 "
                + "/".join(f"{d:%m-%d}" for d in _prior)
                + f"(「第 {streak} 天」只数连续天,不等于题材第 {streak} 天)"
            )
        leader = leader_of([by_code[x] for x in hit])
        amounts = [_f(by_code[x].get("amount")) for x in hit]
        fmvs = [_f(by_code[x].get("float_mv")) for x in hit]
        dirs: Counter[str] = Counter()
        for x in hit:
            for dk in overlap.get(x, ()):
                dirs[dk] += 1
        research = sorted(
            dk
            for dk, n in dirs.items()
            if n >= 2 or (leader and dk in overlap.get(leader["code"], ()))
        )
        name = str(cand.get("cluster_name") or word)
        labels: list[str] = [mt.THEME_ROW_LABEL, *(cand.get("_family") or [])]
        # 认线标签与候选同一份(评审 H1:别名不截断 · 读方 `merged_names` 读到的就是建页时认线用的那一份)
        labels += [x for x in (cand.get("labels") or []) if not str(x).startswith("词族:")]
        _voc = _theme_vocab(hit, by_code, word)
        if _voc:
            # 带前缀(含「:」⇒ `home_line.row_vocab` 不读):建页时候选题材没有这一格,读方认线也不该多一格 ⇒ 两边认出同一份
            labels.append(mt.SHARED_WORDS_LABEL + "/".join(_voc))
        pk = sorted(cand.get("_packages") or [], key=lambda x: -int(x[1]))[: mt.PACKAGE_PRINT_MAX]
        if pk:
            labels.append(mt.PACKAGE_LABEL_PREFIX + " · ".join(f"{p}({n} 家)" for p, n in pk))
        bn = basis_n.get(k) or Counter()
        if bn:
            labels.append("认线:" + " · ".join(f"{b} {n}" for b, n in bn.most_common()))
        rows.append(
            {
                "trade_date": as_of,
                "rank": 0,
                "cluster_key": k,
                "cluster_name": name,
                "alias": None,
                "heterogeneous": False,
                "labels": labels,
                "n_up": n_up,
                "n_blowup": n_z,
                "blowup_rate": z_rate,
                "max_board": max(boards, default=None),
                "leader": leader,
                "streak_days": streak,
                "days_in_window": in_win,
                "peak_up_in_window": peak,
                "premium_yesterday": prem,
                "premium_n": prem_n,
                "market_premium": mkt_prem,
                "market_premium_sd": mkt_sd,
                "premium_negative_sig": prem_sig,
                "amount_yi": round(sum(a for a in amounts if a) / 1e8, 2) if any(amounts) else None,
                "float_mv_median_yi": (
                    round(statistics.median([v for v in fmvs if v]) / 1e8, 1) if any(fmvs) else None
                ),
                "phase_reading": phase,
                "phase_basis": basis,
                "research_overlap": research,
                "hit_codes": [
                    {
                        "code": x,
                        "name": by_code[x].get("stock_name"),
                        "boards": int(by_code[x].get("limit_times") or 1),
                        HOME_KEY: k,
                        HOME_NAME_KEY: name,
                    }
                    for x in hit
                ],
                "first_boards": [x for x in hit if int(by_code[x].get("limit_times") or 1) == 1],
                "second_boards": [x for x in hit if int(by_code[x].get("limit_times") or 1) == 2],
                "high_boards": [x for x in hit if int(by_code[x].get("limit_times") or 1) >= 3],
                "blowup_codes": blow,
                "n_members": len(set(cand.get("_members") or ()) | members),
                "specificity": None,
                "lead_score": None,
            }
        )
        cl_by_key[k] = Cluster(
            key=k,
            name=name,
            hit=list(hit),
            blowup=list(blow),
            members=set(cand.get("_members") or ()) | members,
            n_members=len(set(cand.get("_members") or ()) | members),
        )

    def _amt(r: dict[str, Any]) -> float:
        return float(r.get("amount_yi") or 0.0)

    rows.sort(
        key=lambda r: (-int(r["n_up"]), -int(r.get("max_board") or 0), -_amt(r), r["cluster_key"])
    )
    for i, r in enumerate(rows, start=1):
        r["rank"] = i
    # 🔴 DEC-307:成员原因各异的概念包(当日 ≥ `PACKAGE_MIN_UP` 只涨停 · 不是题材)照样摆出来 —— 「一个包里今天有几只在涨、各涨各的」也是读数
    packages = [
        {
            "code": cl.key,
            "name": cl.alias or cl.name,
            "n_up": len(cl.hit),
            "codes": list(cl.hit)[:8],
            "homes": sorted(
                {
                    str(homes[x].cluster_name or homes[x].cluster_key)
                    for x in cl.hit
                    if homes.get(x) is not None and homes[x].cluster_key
                }
            ),
        }
        for cl in sorted(raw_concepts, key=lambda c: -len(c.hit))
        if cl.heterogeneous and len(cl.hit) >= PACKAGE_MIN_UP
    ][:PACKAGE_LIST_MAX]
    stats = {
        "mode": "theme",
        "parity_rounds": parity_rounds,
        "packages": packages,
        "candidates": len(cands),
        "rows": len(rows),
        "attributed_up": sum(len(v) for v in att_u.values()),
        "up_total": len(ups),
        "carried_by_prev_leader": sum(1 for r in rows if not r["n_up"] and not r["n_blowup"]),
        "basis": dict(Counter(h.basis for h in homes.values())),
        # 兼容 DEC-306 摘要键(运维日报读 `leader_dedupe`):题材行的龙头本来就只在归属票里选 ⇒ 没有换人 / 空出
        "conflicts": [],
        "reassigned": 0,
        "vacated": 0,
        "wave_moved": 0,
        "moved": [],
    }
    return rows, homes, cl_by_key, boards_by_key, stats


def compute_market_mainlines(
    conn: Any, as_of: date, *, mode: str = CLUSTER_MODE, dedupe: bool = True
) -> dict[str, Any]:
    """一天的市场主线面(不落库 · 返 rows + 市场头 + 天梯)· 供 run_* 落库与测试真跑.

    `mode` 只换切簇(`build_clusters(mode=…)`);簇内读数(龙头 / 板位 / 第几天 / 昨停溢价 / 读数 / 强候选)同一套代码算。
    🔴 DEC-257 方案 2:不论 `mode`,同一份涨停池再算一遍同波龙头(`wave_leaders_of`)→ 行 `hit_codes[].wave_rank` +
    行 `wave_leader` + 返回体 `wave_leaders`(None = 这班没算出来 · 主表照写 · 读方退回本行龙头)。
    🔴 DEC-306:`dedupe=True`(生产)⇒ 最后一步 `apply_home_leaders` 一票一源(取代 DEC-287 M-1 去重);返回体 `leader_dedupe`
    统计(None = 没做 / 做失败 ⇒ 行按概念龙头写)。回放脚本用 `dedupe=False` 拿改前形态对拍。
    """
    day_rows = [dict(r) for r in conn.execute(_SQL_LIMIT_DAY, {"d": as_of}).fetchall()]
    ups = [r for r in day_rows if r.get("limit_status") == "U"]
    if not ups:
        return {
            "as_of": str(as_of),
            "rows": [],
            "market": None,
            "ladder": [],
            "n_up": 0,
            "n_blowup": 0,
            "n_down": 0,
            "wave_leaders": [],
        }
    codes = sorted({str(r["code"]) for r in day_rows})
    concept_rows = [dict(r) for r in conn.execute(_SQL_CONCEPTS, {"codes": codes}).fetchall()]
    hist_rows = conn.execute(_SQL_LIMIT_HISTORY, {"d": as_of, "n": HISTORY_TD}).fetchall()
    # DEC-234 B1:取 30 日给簇档案;主线第几天 / 窗内峰值仍只看最近 15 日(读数口径不变)
    history_boards: dict[date, dict[str, int]] = defaultdict(dict)
    day_reasons: dict[date, dict[str, Any]] = defaultdict(dict)  # DEC-257 · 词簇逐日题材票
    for r in hist_rows:
        history_boards[r["trade_date"]][str(r["code"])] = int(r.get("limit_times") or 1)
        day_reasons[r["trade_date"]][str(r["code"])] = r.get("reason")
    _days_15 = set(sorted(history_boards)[-LOOKBACK_TD:])
    history: dict[date, set[str]] = {d: set(v) for d, v in history_boards.items() if d in _days_15}
    prev_days = sorted(d for d in history if d < as_of)
    yesterday = prev_days[-1] if prev_days else None
    yesterday_ups = history.get(yesterday, set()) if yesterday else set()
    pct_today: dict[str, float] = {}
    if yesterday_ups:
        for r in conn.execute(
            _SQL_PCT_TODAY, {"codes": sorted(yesterday_ups), "d": as_of}
        ).fetchall():
            if r.get("pct") is not None:
                pct_today[str(r["code"])] = float(r["pct"])
    # DEC-272 ② · 全市场昨停溢价与噪声尺(同一批昨日涨停票 · 簇溢价的对照基线)
    mkt_prem, mkt_sd, _mkt_n = market_premium_stats(pct_today)
    overlap = _research_overlap(conn)
    by_code = {str(r["code"]): r for r in day_rows}
    clusters, broad = build_clusters(day_rows, concept_rows, mode=mode)
    rows: list[dict[str, Any]] = []
    #: 簇档案用的逐日板数表(概念簇 = 全市场涨停 · 词簇 = 当天为簇名词涨停的票)
    boards_by_key: dict[str, dict[date, dict[str, int]]] = {}
    homes: dict[str, Any] | None = None
    leader_dedupe: dict[str, Any] | None = None
    cl_by_key: dict[str, Cluster] = {cl.key: cl for cl in clusters}
    # 🔴 DEC-307 题材 = 线(生产:概念切簇 + 一票一源)· 失败 ⇒ 本班退回 DEC-306 概念切簇页(ERROR 留痕 · 摘要行标 `theme_fallback`)
    theme_mode = bool(dedupe and mode == "concept")
    theme_fallback: str | None = None
    if theme_mode:
        try:
            # 评审 M4:题材页包在保存点里 —— SQL 级报错不毁外层事务(退回概念切簇页与后面的读照样能跑)
            with conn.transaction():
                rows, homes, cl_by_key, boards_by_key, leader_dedupe = _theme_rows(
                    conn,
                    as_of,
                    by_code,
                    clusters,
                    concept_rows=concept_rows,
                    history=history,
                    history_boards=history_boards,
                    day_reasons=day_reasons,
                    yesterday=yesterday,
                    pct_today=pct_today,
                    mkt_prem=mkt_prem,
                    mkt_sd=mkt_sd,
                    overlap=overlap,
                )
        except Exception as e:  # noqa: BLE001
            theme_fallback = f"{type(e).__name__}: {e!s:.200}"
            logger.error(f"{TASK_ID} · 题材页失败 ⇒ 本班退回概念切簇页 · {theme_fallback}")
            rows, homes, leader_dedupe, boards_by_key = [], None, None, {}
            cl_by_key = {cl.key: cl for cl in clusters}
            theme_mode = False
    for rank, cl in enumerate([] if theme_mode else clusters, start=1):
        hit_rows = [by_code[c] for c in cl.hit]
        leader = leader_of(hit_rows)
        boards = [int(by_code[c].get("limit_times") or 1) for c in cl.hit]
        anchor = anchor_of(cl.key)
        if anchor:
            cl.members, theme_days, boards_by_key[cl.key] = theme_history(
                anchor, cl.hit, cl.blowup, day_reasons, history_boards, as_of, base=cl.members
            )
            hist_for = {d: theme_days.get(d, set()) for d in history}
        else:
            hist_for = history
            boards_by_key[cl.key] = history_boards
        members = cl.members if cl.members else set(cl.hit)
        # 🔴 2026-10-07 F1:峰值只取**本波**(连续在点的这几天)—— 窗内更早一波的峰值不许拿来判「家数腰斩」
        streak, in_win, peak = streak_and_peak(members, hist_for, as_of, peak_in_streak=True)
        prem, prem_n = premium_stats(
            members, hist_for.get(yesterday, set()) if yesterday else set(), pct_today
        )
        prem_sig = premium_negative_significant(prem, prem_n, mkt_prem, mkt_sd)
        n_up, n_z = len(cl.hit), len(cl.blowup)
        z_rate = round(n_z / (n_up + n_z), 4) if (n_up + n_z) else None
        phase, basis = phase_reading(
            streak_days=streak,
            n_up=n_up,
            peak_up=peak,
            max_board=max(boards, default=None),
            blowup_rate=z_rate,
            premium_yesterday=prem,
            premium_negative_sig=prem_sig,
            premium_n=prem_n,
            market_premium=mkt_prem,
            blowup_denom=n_up + n_z,
            n_high=sum(1 for b_ in boards if b_ >= PHASE_CLIMAX_MIN_BOARD),
        )
        _prior = prior_wave_days(members, hist_for, as_of, streak)
        if _prior:
            basis += (
                f" · ⚠️ 非首波读数:本簇成员 {LOOKBACK_TD} 日窗内另有 {len(_prior)} 天 ≥{MIN_CLUSTER_UP} 只涨停 "
                + "/".join(f"{d:%m-%d}" for d in _prior)
                + f"(那几天的涨停原因可能不同 · 「第 {streak} 天」只数连续天,不等于题材第 {streak} 天)"
            )
        amounts = [_f(by_code[c].get("amount")) for c in cl.hit]
        fmvs = [_f(by_code[c].get("float_mv")) for c in cl.hit]
        dirs: Counter[str] = Counter()
        for c in cl.hit:
            for k in overlap.get(c, ()):
                dirs[k] += 1
        research = sorted(
            k
            for k, n in dirs.items()
            if n >= 2 or (leader and k in overlap.get(leader["code"], ()))
        )
        rows.append(
            {
                "trade_date": as_of,
                "rank": rank,
                "cluster_key": cl.key,
                "cluster_name": cl.name,
                "alias": cl.alias,  # 2026-09-23 · 概念名被真名取代时的原概念名(labels 里也有〔概念:…〕)
                "heterogeneous": cl.heterogeneous,  # 2026-09-23 · 成员原因各异 ⇒ activation_cell 不自动建
                "labels": line_labels(cl) + reason_agreement_labels(cl, by_code),
                "n_up": n_up,
                "n_blowup": n_z,
                "blowup_rate": z_rate,
                "max_board": max(boards, default=None),
                "leader": leader,
                "streak_days": streak,
                "days_in_window": in_win,
                "peak_up_in_window": peak,
                "premium_yesterday": prem,
                "premium_n": prem_n,
                "market_premium": mkt_prem,
                "market_premium_sd": mkt_sd,
                "premium_negative_sig": prem_sig,
                "amount_yi": round(sum(a for a in amounts if a) / 1e8, 2) if any(amounts) else None,
                "float_mv_median_yi": (
                    round(statistics.median([v for v in fmvs if v]) / 1e8, 1) if any(fmvs) else None
                ),
                "phase_reading": phase,
                "phase_basis": basis,
                "research_overlap": research,
                "hit_codes": [
                    {
                        "code": c,
                        "name": by_code[c].get("stock_name"),
                        "boards": int(by_code[c].get("limit_times") or 1),
                    }
                    for c in cl.hit
                ],
                "first_boards": [c for c in cl.hit if int(by_code[c].get("limit_times") or 1) == 1],
                "second_boards": [
                    c for c in cl.hit if int(by_code[c].get("limit_times") or 1) == 2
                ],
                "high_boards": [c for c in cl.hit if int(by_code[c].get("limit_times") or 1) >= 3],
                "blowup_codes": cl.blowup,
                "n_members": cl.n_members,
                "specificity": cl.specificity,
                "lead_score": lead_score(n_up, cl.n_members, cl.specificity)
                if cl.specificity is not None
                else None,
            }
        )
    # 🔴 DEC-306 · 一票一源:先认线(`home_line.load_homes` · 读方同一入口),名次改按归属涨停家数排,再算 top 簇的读数 ·
    #    失败 ⇒ 名次与龙头照概念切簇的写(只 warning;派发 / 待分流不读本行名次与龙头,按同一份归属现算)
    #    只在概念切簇(生产主线页 · `CLUSTER_MODE`)上做:同波 / 混合切法把同一个词按首封时刻切成几波,行是「波」不是「线」——
    #    同一句原因对得上同词的每一波,认线认不出它在哪一波(DEC-257 方案 2:同波切法只给同波龙头读数用)
    #    🔴 DEC-307 起生产走题材页(上面 `_theme_rows` · 行本身就是按归属算的);这一段只在题材页失败退回时跑
    if dedupe and mode == "concept" and not theme_mode:
        try:
            from src.fetch.home_line import load_homes, rerank_by_home, row_codes

            universe: set[str] = set(by_code)
            for r in rows:
                universe |= row_codes(r)
            homes = load_homes(conn, rows, universe, as_of)
            rerank_by_home(rows, homes, by_code)
            attach_home_members(rows, homes, by_code)  # #1014:按原因归来的票进归属线的名单
            # 龙头换成归属龙头放在这里(top 簇的成员读数 / 强候选按新龙头与补进的名单算)
            leader_dedupe = apply_home_leaders(rows, homes, by_code, overlap=overlap)
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"{TASK_ID} · 认线失败(本班名次 / 龙头按概念切簇写)· {type(e).__name__}: {e!s:.150}"
            )
            homes = None
            leader_dedupe = None
    # ── DEC-234 · 簇档案 / 成员读数 / 簇内未涨停强候选 · 只对 top 簇算 · 任一读失败只缺那一格 ──
    top_rows = rows[:TOP_N]
    if not theme_mode:
        cl_by_key = {cl.key: cl for cl in clusters}
    for r in rows:
        r["member_readings"] = []
        r["cluster_history"] = []
        r["surge_codes"] = []
    # 🔴 DEC-239 D3 选 A(2026-09-25):簇档案对**全部**簇算(不只 top)—— `direction_phase_leg_guard` 的龙头断板
    #    改读今日行自己的 `cluster_history`(昨日龙头与板数按簇成员算 · 不依赖同 key 前日行);纯函数零成本。
    #    DEC-257:词簇(三种切法都有)「簇成员」逐日 = 当天为簇名词涨停的票(`theme_history` · 2026-09-29 拍板概念切法同修);
    #    概念簇照旧按概念成员 × 全市场逐日涨停(与改动前一致)。
    for r in rows:
        _c = cl_by_key.get(r["cluster_key"])
        mem = (_c.members if _c.members else set(_c.hit)) if _c is not None else set()
        r["cluster_history"] = cluster_history_of(
            mem, boards_by_key.get(r["cluster_key"], history_boards), as_of
        )
    surge = _surge_codes(conn, as_of, top_rows, cl_by_key, set(by_code))
    for r in top_rows:
        r["surge_codes"] = surge.get(r["cluster_key"], [])
    readings = _member_readings(conn, as_of, top_rows, by_code, surge=surge)
    for r in top_rows:
        r["member_readings"] = readings.get(r["cluster_key"], [])
        # 🔴 DEC-306 · 成员行标归属(归本线 · 依据 / 挂名 · 归哪条 / 挂名 · 无线)—— 取代 DEC-264 G1 的「归簇依据」三档
        #    (那三档问的是「原因提没提这个簇」,一只票在几行里各答一遍;归属只答一次)
        if homes is not None:
            from src.fetch.home_line import MEMBER_HOME_TAG_KEY, member_tag

            for _m in r["member_readings"]:
                if isinstance(_m, dict) and _m.get("code"):
                    _m[MEMBER_HOME_TAG_KEY] = member_tag(
                        homes.get(str(_m["code"])), r["cluster_key"]
                    )
    n_down = 0
    try:
        _dn = conn.execute(_SQL_LIMIT_DOWN_COUNT, {"d": as_of}).fetchone()
        n_down = int((dict(_dn) if _dn else {}).get("n") or 0)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"{TASK_ID} · 跌停家数读取失败 · {type(e).__name__}: {e!s:.100}")
    market = None
    try:
        m = conn.execute(_SQL_SENTIMENT, {"d": as_of}).fetchone()
        market = dict(m) if m else None
    except Exception as e:  # noqa: BLE001
        logger.warning(f"{TASK_ID} · 情绪相位行读取失败 · {type(e).__name__}: {e!s:.100}")
    ladder: list[dict[str, Any]] = []
    try:
        ladder = [dict(r) for r in conn.execute(_SQL_THS_LADDER, {"d": as_of}).fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"{TASK_ID} · 同花顺天梯读取失败 · {type(e).__name__}: {e!s:.100}")
    # 🔴 DEC-257 方案 2 · 同波龙头(新分法认龙头):同一份涨停池再按同波切一遍,top 同波簇的龙头写进概念簇行 `hit_codes`
    wave: list[dict[str, Any]] | None
    try:
        _wave_clusters, _ = build_clusters(day_rows, concept_rows, mode="wave")
        wave = wave_leaders_of(day_rows, concept_rows, clusters=_wave_clusters)
    except Exception as e:  # noqa: BLE001 · 同波龙头只是加一格读数:挂了主表照写,读方按「键缺」退回概念龙头
        logger.warning(
            f"{TASK_ID} · 同波龙头计算失败(本班不写同波读数 · 读方退回本行龙头)· {type(e).__name__}: {e!s:.150}"
        )
        wave = None
    annotate_wave_leaders(rows, wave)
    # 🔴 DEC-306 · 一票一源:切簇与读数算完之后的最后一步(取代 DEC-287 M-1 去重)· 失败 ⇒ 行按概念龙头写(只 warning ·
    #    派发 / 待分流不读本行龙头,按同一份归属现算 ⇒ 这里失败不改判法,只是页上龙头格回到概念龙头)
    # 🔴 DEC-306:同波龙头读数指向它的归属线(龙头已在名次重排之后换过)
    if homes is not None:
        try:
            repoint_wave_to_home(rows, homes, wave)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"{TASK_ID} · 同波龙头指向归属线失败 · {type(e).__name__}: {e!s:.150}")
    return {
        "as_of": str(as_of),
        "rows": rows,
        "market": market,
        "ladder": ladder,
        "n_up": len(ups),
        "n_blowup": len(day_rows) - len(ups),
        "n_down": n_down,
        "wave_leaders": wave,
        "leader_dedupe": leader_dedupe,
        # 🔴 DEC-307:这一班是不是题材页(False + `theme_fallback` 原因 = 题材页失败退回概念切簇页)
        "theme_mode": theme_mode,
        "theme_fallback": theme_fallback,
        "yesterday": str(yesterday) if yesterday else None,
        "broad": [
            {
                "name": b.name,
                "key": b.key,
                "n_up": len(b.hit),
                "n_members": b.n_members,
                "max_board": max(
                    (int(by_code[c].get("limit_times") or 1) for c in b.hit), default=None
                ),
            }
            for b in broad[:8]
        ],
    }


WAVE_LEADER_LEGEND = (
    "**同波龙头 = 同波首封 + 涨停原因认出的领涨票**(DEC-257 方案 2 · 同波 = 首封相差 "
    f"≤{WAVE_MINUTES} 个交易分钟且涨停原因共享题材词 · 预裁「龙头」档与高潮龙头通道认同波龙头)· "
    "🔴 DEC-307 起「龙头」列 = 归属这个题材的涨停票里的龙头(连板 → 首封 → 封单 / 流通)· "
    "它断板 / 换龙只是高度里的一个事实(照印读数)· 派发 / 待分流看本线线状态(DEC-312)"
)


#: 一票一源读法句(证据包主线页 / 摘要行共用 · DEC-306 · 取代 DEC-287 M-1)
LEADER_DEDUPE_LEGEND = (
    "**一票一源(DEC-306)· 题材 = 线(DEC-307)**:每只票按「市场说它为什么动」(涨停原因 · 板块异动快讯 · 裁定;自家公告 / 快讯只作旁证 · DEC-310;"
    "都没有看主驱动)只归**一条**线 = 一个题材;一行 = 这个题材当天的样子 —— 家数 / 炸板 / 最高板 / 龙头 / 第几天 / 峰值 / "
    "昨停溢价 / 读数全按归属这个题材的票算 · 派发 / 待分流按同一份归属判"
)


def leader_dedupe_line(stats: dict[str, Any] | None) -> str:
    """龙头归属统计一句(纯函数 · 摘要行 / 页头 / 运维日报共用 · DEC-306)· None ⇒ 「本班未做归属」."""
    if not stats:
        return "本班未做归属(行按概念龙头写 · 龙头可能是挂名的票)"
    b = stats.get("basis") or {}
    if stats.get("mode") == "theme":  # 🔴 DEC-307 题材页:一行 = 一个题材 · 龙头本来就只在归属票里选
        return (
            f"题材页 {int(stats.get('rows') or 0)} 行(候选 {int(stats.get('candidates') or 0)})· 归属涨停 "
            f"{int(stats.get('attributed_up') or 0)} / {int(stats.get('up_total') or 0)} · 认线 {int(stats.get('parity_rounds') or 0)} 遍收敛 · "
            f"依据 原因 {int(b.get('reason') or 0)} / 快讯 {int(b.get('flash') or 0)} / 主驱动 {int(b.get('driver') or 0)} / 无线 {int(b.get('none') or 0)} 只"
        )
    return (
        f"龙头按归属换人 {int(stats.get('reassigned') or 0)} 线 · 无归属涨停票(无龙头){int(stats.get('vacated') or 0)} 线 · "
        f"归属依据 原因 {int(b.get('reason') or 0)} / 主驱动 {int(b.get('driver') or 0)} / 无线 {int(b.get('none') or 0)} 只"
    )


def wave_leader_cell(r: dict[str, Any], computed: bool | None = None) -> str:
    """表格「同波龙头」格(页 / 摘要共用 · DEC-257 方案 2)· 本簇内的同波龙头 或 — / 读数缺(纯函数).

    `computed` = 这班算没算出同波读数(摘要侧由返回体 `wave_leaders` 判;库行侧传 None ⇒ 按 `hit_codes` 键判)。
    """
    known, wl = row_wave_leader(r)
    wl = wl or r.get("wave_leader")
    if computed is None:
        computed = known
    if not computed:
        return "读数缺(按本行龙头)"
    if not wl:
        return "—"
    same = str(wl.get("code")) == str(
        r.get("leader_code") or (r.get("leader") or {}).get("code") or ""
    )
    boards = wl.get("boards")
    return (
        f"{wl.get('code')} {wl.get('name') or ''} {boards if boards is not None else '?'}板 · 同波#{wl.get('wave_rank')}"
        + ("(=本行龙头)" if same else "")
    )


def wave_leaders_line(wave: list[dict[str, Any]]) -> str:
    """同波 top 簇龙头一行(页 / 摘要共用 · 含不在主线页任何一行的 —— 它们照样作为「市场主线龙头(同波)」上候选面第一项,
    只是没有簇读数 · 2026-09-29用户拍板(略))."""
    cells = []
    for w in wave:
        where = (
            f"簇#{w['concept_rank']} {w.get('concept_name') or ''}"
            if w.get("concept_rank") is not None
            else "不在主线页任何一行(照样上候选面 · 无簇读数)"
        )
        name = wave_display_name(w)
        mix = w.get(WAVE_HOME_MIX_KEY) or []
        extra = ""
        if len(mix) > 1:
            extra += (
                " · 归属 "
                + " / ".join(f"{k} {n}" for k, n in mix[:4])
                + (" …" if len(mix) > 4 else "")
            )
        if w.get("wave_name") and str(w["wave_name"]) != name:
            extra += f" · 原因高频词「{w['wave_name']}」"
        cells.append(
            f"#{w['rank']} {name}({w.get('hit_n')}家 · {w.get('first_time_span') or '—'}"
            + ("" if w.get("path") == "wave" else " · 概念兜底簇")
            + extra
            + f")→ {w.get('leader_code')} {w.get('leader_name') or ''} {w.get('leader_boards')}板 · {where}"
        )
    return "同波 top 簇龙头(DEC-257 方案 2 · 摘要行 `wave_leaders`):" + " ‖ ".join(cells)


def activation_cell(r: dict[str, Any]) -> str:
    """表格「激活」格(页 / 摘要共用)· ✓ + 依据 或 —(判据 `activation_eligible`)."""
    # 🔴 2026-10-09(`#851` ②):`heterogeneous` 只在当场算出的内存行上,**不落库**;证据包页从库里读回的行没有它 ⇒
    #    同一簇摘要印「— 成员原因各异」、页上印「✓ 连续第 N 天」(10-08 簇 286 新型城镇化 / 314 长安汽车概念)。
    #    库行的 `labels` 里已落「成员原因各异」标记 ⇒ 两路同认,页 / 摘要同一结论。
    _het = bool(r.get("heterogeneous")) or any(
        "成员原因各异" in str(x) for x in (r.get("labels") or [])
    )
    if _het:
        # 2026-09-23用户拍板:成员涨停原因各异的概念簇不算达标(它仍在页上);DEC-239 D3 起簇一律不立方向
        return "— 成员原因各异"
    ld = r.get("leader") or {}
    ok, why = activation_eligible(
        streak_days=int(r.get("streak_days") or 0),
        n_up=int(r.get("n_up") or 0),
        max_board=r.get("max_board"),
        leader_first_time=ld.get("first_time") if ld else r.get("leader_first_time"),
        premium_yesterday=_f(r.get("premium_yesterday")),
    )
    return f"✓ {why}" if ok else "—"


def _summary_md(res: dict[str, Any], top_n: int = TOP_N) -> str:
    m = res.get("market") or {}
    head = (
        f"## 市场主线 · {res['as_of']} · 涨停 {res['n_up']} · 炸板 {res['n_blowup']}"
        + (
            f" · 最高板 {m.get('max_board_height')} · 炸板率 {float(m['blowup_rate']) * 100:.0f}%"
            if m.get("blowup_rate") is not None
            else ""
        )
        + (
            f" · 昨停溢价 {float(m['yesterday_limit_premium']):+.2f}%"
            if m.get("yesterday_limit_premium") is not None
            else ""
        )
        + (f" · 相位 {m.get('phase')}" if m.get("phase") else "")
    )
    if res.get("n_down") is not None:
        head += f" · 跌停 {res['n_down']}"
    # 集中度:top1 簇占全部涨停的比例 —— 低 = 扩散日(没有主线本身就是读数),高 = 有主线
    if res.get("rows") and res.get("n_up"):
        head += f" · top1 簇占比 {int(res['rows'][0]['n_up']) / int(res['n_up']) * 100:.0f}%"
    wave = res.get("wave_leaders")
    lines = [
        head,
        f"- {WAVE_LEADER_LEGEND}",
        f"- {LEADER_DEDUPE_LEGEND}(本班:{leader_dedupe_line(res.get('leader_dedupe'))})",
        "",
        "| # | 簇 id | 簇 | 家数/炸 | 最高板 | 龙头 | 同波龙头 | 第几天 | 昨停溢价 | 读数 | 激活 | 研究重叠 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in res["rows"][:top_n]:
        ld = r.get("leader") or {}
        lines.append(
            f"| {r['rank']} | {r['cluster_id'] if r.get('cluster_id') is not None else '-'} | {r['cluster_name']}"
            + (f"〔{' · '.join(r['labels'][:3])}〕" if r.get("labels") else "")
            + f" | {r['n_up']}/{r['n_blowup']} | {r.get('max_board') or '-'} | "
            + (f"{ld.get('code')} {ld.get('name')} {ld.get('boards')}板" if ld else "-")
            + " | "
            + wave_leader_cell(r, wave is not None)
            + f" | {r['streak_days']} | "
            + (f"{r['premium_yesterday']:+.1f}%" if r.get("premium_yesterday") is not None else "—")
            + f" | {PHASE_LABELS.get(r['phase_reading'], r['phase_reading'])} | "
            + activation_cell(r)
            + " | "
            + (",".join(r.get("research_overlap") or []) or "🔴 研究面之外")
            + " |"
        )
    surge_lines = [
        f"- {r['cluster_name']}:"
        + " · ".join(
            f"{x['code']}{x.get('name') or ''} {x['pct']:+.1f}%" for x in r["surge_codes"][:6]
        )
        for r in res["rows"][:top_n]
        if r.get("surge_codes")
    ]
    if surge_lines:
        lines += [
            "",
            f"簇内未涨停强候选(第五点火源 `mainline_member_surge` · DEC-234 A3 · ≥+{SURGE_MIN_PCT:.0f}% ∧ 站上 MA20 ∧ 收在振幅上半 ∧ 未涨停 · 命中日 = 点火日):",
            *surge_lines,
        ]
    if wave:
        lines += ["", wave_leaders_line(wave)]
    if res.get("broad"):
        lines.append("")
        lines.append(
            f"宽概念背景(成员 > {MAX_CLUSTER_MEMBERS} 只 · 只印不排名):"
            + " · ".join(f"{b['name']} {b['n_up']}/{b['n_members']}" for b in res["broad"])
        )
    return "\n".join(lines)


def insert_params(r: dict[str, Any]) -> dict[str, Any]:
    """一条内存行 → `_SQL_INSERT` 参数(纯函数 · 写方与集成测同一条路)· JSONB 列按原样 `json.dumps`
    (DEC-257 方案 2 的 `hit_codes[].wave_rank / wave_key` 随 `hit_codes` 落库,不加列)."""
    ld = r.get("leader") or {}
    return {
        **{
            k: r.get(k)
            for k in (
                "trade_date",
                "rank",
                "cluster_key",
                "cluster_name",
                "n_up",
                "n_blowup",
                "blowup_rate",
                "max_board",
                "streak_days",
                "days_in_window",
                "peak_up_in_window",
                "premium_yesterday",
                "premium_n",
                "market_premium",
                "market_premium_sd",
                "premium_negative_sig",
                "amount_yi",
                "float_mv_median_yi",
                "phase_reading",
                "phase_basis",
                "n_members",
                "specificity",
                "lead_score",
            )
        },
        "labels": json.dumps(r["labels"], ensure_ascii=False),
        "cluster_id": r.get("cluster_id"),
        "leader_code": ld.get("code"),
        "leader_name": ld.get("name"),
        "leader_boards": ld.get("boards"),
        "leader_first_time": ld.get("first_time"),
        "leader_open_times": ld.get("open_times"),
        "leader_fd_yi": ld.get("fd_yi"),
        "leader_float_mv_yi": ld.get("float_mv_yi"),
        "research_overlap": json.dumps(r["research_overlap"], ensure_ascii=False),
        "hit_codes": json.dumps(r["hit_codes"], ensure_ascii=False),
        "first_boards": json.dumps(r["first_boards"], ensure_ascii=False),
        "second_boards": json.dumps(r["second_boards"], ensure_ascii=False),
        "high_boards": json.dumps(r["high_boards"], ensure_ascii=False),
        "blowup_codes": json.dumps(r["blowup_codes"], ensure_ascii=False),
        "member_readings": json.dumps(
            r.get("member_readings") or [], ensure_ascii=False, default=str
        ),
        "cluster_history": json.dumps(
            r.get("cluster_history") or [], ensure_ascii=False, default=str
        ),
        "surge_codes": json.dumps(r.get("surge_codes") or [], ensure_ascii=False, default=str),
    }


def rebuild_after_rulings(court_d: date) -> dict[str, Any]:
    """研判场收工后:当晚裁过归属(`stock_line_ruling` · 数据日 · 研判场)⇒ 按裁定重建那一天的主线页(DEC-306 · 评审 M8).

    主线页 20:02 终值班落库的龙头 / 名单 / 名次 / 成员归属标签在 00:01 研判场裁定之前就冻结了 ⇒ 不重建的话,
    线脉搏「昨夜龙头」、预裁角色「龙头」、证据包主线页读到的还是裁定前的样子,与派发判断(现算归属)分裂。
    建页只读库、删后插幂等(与 20:02 终值班同一个函数)· 没有裁定 ⇒ 不动。"""
    with db_session() as conn:
        r = conn.execute(
            "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %s",
            (court_d,),
        ).fetchone()
        d = (dict(r) if r else {}).get("d")
        if d is None:
            return {"status": "skip", "why": "主线页无行"}
        has = conn.execute(
            "SELECT to_regclass('public.stock_line_ruling') IS NOT NULL AS ok"
        ).fetchone()
        if not (dict(has) if has else {}).get("ok"):
            return {"status": "skip", "why": "裁定表未建", "data_day": str(d)}
        n = conn.execute(
            "SELECT count(*) AS n FROM stock_line_ruling WHERE trade_date = %s AND source_task = 'mainline_review'",
            (d,),
        ).fetchone()
        n_rul = int((dict(n) if n else {}).get("n") or 0)
    if not n_rul:
        return {"status": "skip", "why": "当晚没有归属裁定", "data_day": str(d)}
    res = run_market_mainline_daily(d)
    return {"status": "rebuilt", "data_day": str(d), "rulings": n_rul, "result": res}


#: 主线页旧版进版本库的 ledger 名(C-3 · M105)
PAGE_VERSION_LEDGER = "market_mainline_daily"


# rule:lookback.append_only
def archive_page(conn: Any, d: date, *, source: str) -> int:
    """整日重写之前:把这一天现行的整页(若有)追加进版本库 ⇒ 返新版本号(没有旧页 = 1 · 0357 之前建的页算第 1 版).

    版本库一行 = 一整页 `{page_version, built_at, rows: [...]}`(`to_jsonb` 整行 · 列增删不用改这里)· 不提交。"""
    from src.db.ledger_versions import append_versions, snapshot_table_rows

    rows = snapshot_table_rows(conn, "market_mainline_daily", "trade_date", d)
    if not rows:
        return 1
    vs = [int(r["page_version"]) for r in rows if r.get("page_version") is not None]
    cur_v = max(vs) if vs else 1
    built = max((str(r.get("built_at") or r.get("created_at") or "") for r in rows), default="")
    append_versions(
        conn,
        PAGE_VERSION_LEDGER,
        d,
        [
            (
                f"v{cur_v}",
                {
                    "page_version": cur_v,
                    "built_at": built or None,
                    "rows": sorted(rows, key=lambda r: int(r.get("rank") or 0)),
                },
            )
        ],
        source=source,
    )
    return cur_v + 1


def mainline_page_asof(conn: Any, d: date, *, as_of: Any = None) -> dict[str, Any]:
    """某数据日截至 `as_of` 那一刻在用的那一版主线页(C-3 · 研判场 / 庭回看自己读的是哪一版)⇒
    `{trade_date, page_version, built_at, rows, source: current|archived|none}`(`as_of` 缺省 = 现行版)."""
    from psycopg.rows import dict_row as _dr

    from src.db.ledger_versions import snapshot_table_rows

    cur_rows = snapshot_table_rows(conn, "market_mainline_daily", "trade_date", d)
    cur_v = max((int(r["page_version"]) for r in cur_rows if r.get("page_version")), default=None)
    cur_built = max(
        (str(r.get("built_at") or r.get("created_at") or "") for r in cur_rows), default=""
    )

    def _cur() -> dict[str, Any]:
        return {
            "trade_date": d,
            "page_version": cur_v or (1 if cur_rows else None),
            "built_at": cur_built or None,
            "rows": sorted(cur_rows, key=lambda r: int(r.get("rank") or 0)),
            "source": "current" if cur_rows else "none",
        }

    if as_of is None:
        return _cur()
    with conn.cursor(row_factory=_dr) as cur:
        cur.execute(
            "SELECT payload FROM ledger_row_versions WHERE ledger = %s AND trade_date = %s ORDER BY computed_at, id",
            (PAGE_VERSION_LEDGER, d),
        )
        olds = [dict(r["payload"]) for r in cur.fetchall()]
    t = as_of.isoformat()
    # 现行版建于 as_of 之前 ⇒ 现行版;否则取建于 as_of 之前的最后一个旧版
    if cur_rows and cur_built and _iso_le(cur_built, t):
        return _cur()
    cand = [o for o in olds if o.get("built_at") and _iso_le(str(o["built_at"]), t)]
    if not cand:
        return {
            "trade_date": d,
            "page_version": None,
            "built_at": None,
            "rows": [],
            "source": "none",
        }
    o = max(cand, key=lambda x: int(x.get("page_version") or 0))
    return {
        "trade_date": d,
        "page_version": o.get("page_version"),
        "built_at": o.get("built_at"),
        "rows": list(o.get("rows") or []),
        "source": "archived",
    }


def _iso_le(a: str, b: str) -> bool:
    """两个 ISO 时刻串比先后(带时区 · 解析失败按字符串比)."""
    from datetime import datetime as _dt

    try:
        return _dt.fromisoformat(a) <= _dt.fromisoformat(b)
    except ValueError:
        return a <= b


def run_market_mainline_daily(as_of: date | None = None) -> dict[str, Any]:
    """一次落库(幂等 · 按数据日整日重写 · 🔴 C-3:旧版先进版本库 · 新版 page_version + 1)· 返如实计数."""
    d0 = as_of or today_cn()
    with db_session() as conn:
        d = _latest_data_day(conn, d0)
        res = compute_market_mainlines(conn, d)
        id_stats = assign_cluster_ids_db(conn, d, res["rows"])  # 先读回同日 / 前日 id 再整日重写
        # 🔴 全盘复盘 12-03 C-3(M105):整日重写之前把旧版整页追加进版本库(不删旧版)· 新版标 page_version / built_at
        page_version = archive_page(conn, d, source="run_market_mainline_daily")
        cur = conn.cursor()
        cur.execute("DELETE FROM market_mainline_daily WHERE trade_date = %s", (d,))
        for r in res["rows"]:
            cur.execute(_SQL_INSERT, insert_params(r))
        cur.execute(
            "UPDATE market_mainline_daily SET page_version = %s, built_at = now() WHERE trade_date = %s",
            (page_version, d),
        )
        conn.commit()
    # Cowork 直读口(与 restructuring_scan 同型 · category 'theme' 在 ck_intraday_category 枚举内)
    try:
        from src.fetch.intel_jobs import insert_local_fetch

        top = res["rows"][:TOP_N]
        insert_local_fetch(
            date=d,
            task_id=TASK_ID,
            category="theme",
            scope="global",
            stock_codes=sorted({h["code"] for r in top for h in r["hit_codes"]}),
            themes=[r["cluster_name"] for r in top],
            data_layer={
                "source": "mcp_real",
                "as_of": str(d),
                "market": {
                    k: (float(v) if hasattr(v, "__float__") and not isinstance(v, str) else v)
                    for k, v in (res.get("market") or {}).items()
                },
                "ladder": res.get("ladder"),
                "broad": res.get("broad"),
                "rows": [
                    {k: v for k, v in r.items() if k not in ("trade_date",)}
                    | {"trade_date": str(r["trade_date"])}
                    for r in top
                ],
                "n_clusters_total": len(res["rows"]),
                "n_down": res.get("n_down"),
                # 🔴 DEC-257 方案 2 · 同波龙头全量(top 同波簇 · 含不在主线页任何一行的 · None = 这班没算出来)
                "wave_leaders": res.get("wave_leaders"),
                # 🔴 DEC-306 一票一源统计(换人 / 空出 / 归属依据分布 · None = 这班没做归属)· DEC-307 起题材页统计同键
                "leader_dedupe": res.get("leader_dedupe"),
                # 🔴 DEC-307 题材 = 线:这一班是不是题材页 · 退回概念切簇页的原因
                "theme_mode": res.get("theme_mode"),
                "theme_fallback": res.get("theme_fallback"),
            },
            analysis_layer={
                "summary_md": _summary_md(res),
                "n_up": res["n_up"],
                "n_blowup": res["n_blowup"],
                "outside_research_n": sum(1 for r in top if not r["research_overlap"]),
                "n_surge": sum(len(r.get("surge_codes") or []) for r in top),
                "n_activatable": sum(1 for r in top if activation_cell(r) != "—"),
            },
            meta_layer={
                "version": "v1",
                "dec": "DEC-233 市场主线层 · DEC-234 簇档案 / 成员读数 / 强候选 / 激活判据 · DEC-257 方案 2 同波龙头",
                "semantics": (
                    "🔴 DEC-307 一行 = 一个题材(键 = 题材键 reason:<题材词> · 簇 id 跟题材走 · 读数按归属票)· 当日涨停池按同花顺概念 + 涨停原因切簇只用来出候选题材与别名 · "
                    f"龙头另按同波首封(≤{WAVE_MINUTES} 交易分钟)+ 涨停原因题材词认(wave_leaders · hit_codes[].wave_rank)· "
                    "只摆读数不给结论 · phase_reading 是显示标签 · 不是买入资格(买入硬闸 = 红旗 hard · 程序底线 · 派发禁新买)"
                ),
                "base_rates": BOARD_BASE_RATES,
                "external": EXTERNAL_PROMO_LINE,
            },
            data_freshness="L3_today",
        )
    except Exception as e:  # noqa: BLE001 · 摘要行失败不影响主表(主表才是读方)
        logger.error(f"{TASK_ID} · intraday_analysis 摘要落库失败 · {type(e).__name__}: {e!s:.150}")
    stats = {
        "as_of": str(d),
        "requested": str(d0),
        "n_up": res["n_up"],
        "n_blowup": res["n_blowup"],
        "clusters": len(res["rows"]),
        "outside_research": sum(1 for r in res["rows"] if not r["research_overlap"]),
        "cluster_ids": id_stats,
        "wave_leaders": (len(res["wave_leaders"]) if res.get("wave_leaders") is not None else None),
        "leader_dedupe": (
            {k: v for k, v in res["leader_dedupe"].items() if k != "moved"}
            if res.get("leader_dedupe")
            else None
        ),
        "top": [(r["cluster_name"], r["n_up"], r["phase_reading"]) for r in res["rows"][:5]],
    }
    logger.info(f"{TASK_ID}: {stats}")
    return stats


@scheduled_job(
    trigger="cron",
    operation="market_mainline_daily",
    trading_day_only=True,
    hour=16,
    minute=20,
    day_of_week="mon-fri",
)
def job_market_mainline_daily() -> dict[str, Any]:
    """交易日 16:20 · 市场主线日表首班(涨停池 16:05 iFinD 问财单写之后)· 0-LLM."""
    return run_market_mainline_daily()


@scheduled_job(
    trigger="cron",
    operation="market_mainline_daily_final",
    trading_day_only=True,
    hour=20,
    minute=2,
    day_of_week="mon-fri",
)
def job_market_mainline_daily_final() -> dict[str, Any]:
    """交易日 20:02 · 终值班(20:00 `sentiment_phase` verified 槽之后 · 20:08 证据包建包之前)· 幂等重写."""
    return run_market_mainline_daily()


__all__ = [
    "BOARD_BASE_RATES",
    "carry_line",
    "EXTERNAL_PROMO_LINE",
    "PHASE_LABELS",
    "REASON_TOKEN_FAMILIES",
    "TASK_ID",
    "TOP_N",
    "ACT_DAY1_N_UP",
    "HISTORY_TD",
    "SURGE_MIN_PCT",
    "WAVE_MINUTES",
    "CLUSTER_MODE",
    "CLUSTER_MODES",
    "Cluster",
    "activation_cell",
    "activation_eligible",
    "anchor_hit",
    "anchor_of",
    "cluster_history_of",
    "assign_cluster_ids",
    "assign_cluster_ids_db",
    "backfill_cluster_ids",
    "select_surge",
    "board_bucket",
    "build_clusters",
    "compute_market_mainlines",
    "family_cluster_name",
    "job_market_mainline_daily",
    "job_market_mainline_daily_final",
    "home_view",
    "leader_of",
    "line_labels",
    "normalize_reason_token",
    "phase_reading",
    "market_premium_stats",
    "premium_negative_significant",
    "premium_of",
    "premium_stats",
    "reason_family",
    "reason_tokens",
    "run_market_mainline_daily",
    "streak_and_peak",
    "strength_key",
    "theme_history",
    "theme_keys",
    "token_kind",
    "trading_minutes",
    "wave_components",
    "WAVE_KEY_KEY",
    "WAVE_LEADER_LEGEND",
    "WAVE_RANK_KEY",
    "LEADER_DEDUPE_LABEL",
    "LEADER_DEDUPE_LEGEND",
    "LEADS_KEY",
    "MEMBER_ONLY_KEY",
    "apply_home_leaders",
    "attach_home_members",
    "repoint_wave_to_home",
    "leader_dedupe_line",
    "wave_membership",
    "annotate_wave_leaders",
    "insert_params",
    "row_wave_leader",
    "wave_leader_cell",
    "wave_leader_map",
    "annotate_wave_home_mix",
    "wave_display_name",
    "wave_leaders_line",
    "wave_leaders_of",
]


if (
    __name__ == "__main__"
):  # pragma: no cover · 一次性回填入口(DEC-239 D3 · 2026-09-25)+ 重算指定日(W1-F F.1 · 2026-10-14)
    import argparse
    from datetime import date as _date

    _ap = argparse.ArgumentParser(
        description="market_mainline_daily · 簇 id 存量回填 / 按日重算落库"
    )
    _ap.add_argument(
        "--backfill-ids", action="store_true", help="按同 key 继承给存量行补 cluster_id"
    )
    _ap.add_argument(
        "--recompute",
        action="store_true",
        help="[--from, --to] 内每个有涨停池的交易日跑一遍 run_market_mainline_daily(整日重写 · 幂等 · 含摘要行)",
    )
    _ap.add_argument("--from", dest="d0", required=True)
    _ap.add_argument("--to", dest="d1", required=True)
    _a = _ap.parse_args()
    if _a.backfill_ids:
        print(backfill_cluster_ids(_date.fromisoformat(_a.d0), _date.fromisoformat(_a.d1)))
    if _a.recompute:
        with db_session() as _c:
            _days = [
                r["trade_date"]
                for r in _c.execute(
                    "SELECT DISTINCT trade_date FROM limit_list_daily WHERE trade_date BETWEEN %s AND %s ORDER BY 1",
                    (_date.fromisoformat(_a.d0), _date.fromisoformat(_a.d1)),
                ).fetchall()
            ]
        for _d in _days:
            print(run_market_mainline_daily(as_of=_d))
