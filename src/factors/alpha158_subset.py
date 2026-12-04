"""Alpha158 子集 · 纯 pandas/numpy 零依赖移植(微软 Qlib Alpha158 公式).

⚠️ DEC-098 钦定(2026-05-31 · P6)· Alpha158 粗筛 enabler
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-098-winrate-p6-alpha158-subset-2026-05-31.md
      docs/proposals/QLIB_EVALUATION_2026-05-31.md §7.2(全家桶 NO-GO · 仅公式选择性 GO)

────────────────────────────────────────────────────────────
定位(只做什么 + 不做什么)
────────────────────────────────────────────────────────────
- ✅ 移植 Alpha158 的 **158 因子计算公式**(纯 OHLCV 函数)的高信噪低换手子集(30 个)
- ❌ **不装 Qlib · 不引模型(LightGBM/DL)· 不引回测引擎(TopkDropout)**(范式撞核心优势 · 见评估 §4)
- 用途:R1 物理筛 / r1_early_discovery / R4 early_scan 的**粗筛预筛信号** · 喂 skill-90 细化输入
- **降级 informational 喂 LLM · 不自动 veto · 人审保留**(契合 Qlib 评估 §7.3 条件性 GO + P3 拍板-3"看但不否决")

────────────────────────────────────────────────────────────
point-in-time(保住核心优势)
────────────────────────────────────────────────────────────
- 所有 rolling 算子**只用截止当前行的历史**(backward-looking)· 盘前用实时数据现算 = 天然规避 look-ahead
- 公式从微软 Qlib `qlib/contrib/data/loader.py` Alpha158DL 逐字移植(WebFetch raw 2026-05-31 核实)

────────────────────────────────────────────────────────────
⚠️ alpha decay caveat(大路货因子 · 务必带入)
────────────────────────────────────────────────────────────
Alpha158 是被广泛采用的通用技术因子(策略拥挤 → alpha decay · arXiv:2512.11913)·
**作描述性特征 + 交叉验证 · 不当独立 alpha · 不自动排序/veto**。A 股特色层(涨跌停梯队 / 游资 /
题材生命周期 · skill-21~30/65~73)仍是主力 · 本子集仅补滚动技术面。

────────────────────────────────────────────────────────────
Qlib 算子语义(LLM 解读须知 · 防误读)
────────────────────────────────────────────────────────────
- `ROC{d}` = Ref(close,d)/close = close[t-d]/close[t] · **<1 = 期间价升**(反直觉 · 忠实 Qlib)
- `MA{d}`  = mean(close,d)/close · <1 = 现价在均线上方(强势)
- `STD{d}` = std(close,d)/close · 越大波动越高
- `BETA{d}`= 线性回归斜率/close · >0 = 上行趋势 · <0 = 下行
- `RSQR{d}`= 回归 R²(0-1) · 越接近 1 趋势越线性(干净)
- `RESI{d}`= 末点回归残差/close · 偏离趋势线程度
- `CORR{d}`= corr(close, log(volume+1)) · 量价配合度(正 = 价量齐升)
"""

from __future__ import annotations

import logging
import math

import numpy as np
import pandas as pd

logger = logging.getLogger("factors.alpha158_subset")

# 中长窗钦定 · 低换手 · 避短窗(5/10)高换手噪声(用户钦定方向 · 评估 §8 F-1)
WINDOWS: tuple[int, int, int] = (20, 30, 60)

_EPS = 1e-12
_REQUIRED_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "volume")

# 30 个高信噪低换手因子(用户钦定 ~30)· 核心 6 族(ROC/MA/STD/RSQR/RESI/CORR)+ BETA 补全回归三件套
# + 60 窗范围/量能/持续性补充(MAX/MIN/RSV/WVMA/VSTD/CNTD/CORD/QTLU/QTLD)
FACTOR_NAMES: tuple[str, ...] = (
    # ── 核心 6 族 × [20/30/60](用户钦定优先)──
    "ROC20",
    "ROC30",
    "ROC60",  # 动量(Qlib 反直觉语义)
    "MA20",
    "MA30",
    "MA60",  # 均线位置
    "STD20",
    "STD30",
    "STD60",  # 波动
    "RSQR20",
    "RSQR30",
    "RSQR60",  # 趋势 R²
    "RESI20",
    "RESI30",
    "RESI60",  # 趋势残差
    "CORR20",
    "CORR30",
    "CORR60",  # 量价相关
    # ── BETA 补全回归三件套(slope + R² + resid)──
    "BETA20",
    "BETA30",
    "BETA60",  # 趋势斜率
    # ── 60 窗补充(范围位置 / 量能 / 持续性)──
    "MAX60",  # 60d 高点位置
    "MIN60",  # 60d 低点位置
    "RSV60",  # 随机指标(60d 区间位置)
    "WVMA60",  # 波动加权量能比
    "VSTD60",  # 量波动
    "CNTD60",  # 涨跌天数差(趋势持续性)
    "CORD60",  # 量价变化相关(背离信号)
    "QTLU60",  # 上分位(0.8)位置
    "QTLD60",  # 下分位(0.2)位置
)


def _round_sig(value: float, sig: int = 6) -> float:
    """6 有效数字取整(跨尺度合理 · 对小值如 BETA~0.008 不失精度 · JSON-clean)."""
    if value == 0.0:
        return 0.0
    digits = sig - 1 - math.floor(math.log10(abs(value)))
    return round(value, digits)


def _last(series: pd.Series) -> float | None:
    """取 as-of(最后一行)值 · NaN/inf → None · 6 有效数字(JSON-safe informational)."""
    if len(series) == 0:
        return None
    val = series.iloc[-1]
    if val is None:
        return None
    fval = float(val)
    if not np.isfinite(fval):
        return None
    return _round_sig(fval)


def _rolling_ols(series: pd.Series, window: int) -> tuple[pd.Series, pd.Series, pd.Series]:
    """rolling OLS(close vs x=0..d-1)· 返 (slope, rsquare, resid_last) Series · point-in-time.

    数值稳定:中心化 x(xc = x - x̄ · sum(xc)=0)· sxy_c/syy_c 直接算中心化量 · 避 sum-then-subtract
    灾难性抵消(大 close 值下 RSQR 失真)· 交叉验证 vs numpy.polyfit(test 锁)。

    - slope = Σ(xc·y)/Σ(xc²)  · 斜率(close 单位/步)
    - r²    = (Σxc·y)²/(Σxc²·Σ(y-ȳ)²)
    - resid = y[t] - fitted[t] · fitted[t] = ȳ + slope·(d-1)/2(末点拟合值)
    """
    n = len(series)
    nan = pd.Series(np.nan, index=series.index, dtype=float)
    if window < 2 or n < window:
        return nan, nan.copy(), nan.copy()
    xc = np.arange(window, dtype=float) - (window - 1) / 2.0
    sxx_c = float(np.dot(xc, xc))  # 常数 Σxc²
    ymean = series.rolling(window).mean()
    sxy_c = series.rolling(window).apply(lambda w: float(np.dot(xc, w)), raw=True)
    syy_c = series.rolling(window).apply(lambda w: float(np.sum((w - w.mean()) ** 2)), raw=True)
    slope = sxy_c / sxx_c
    fitted_last = ymean + slope * ((window - 1) / 2.0)
    resid = series - fitted_last
    rsquare = (sxy_c * sxy_c) / (sxx_c * syy_c)
    # OLS R² 理论 ∈ [0,1] · clip 防两遍方差浮点舍入致 >1 不可能值漏给 LLM(code-review HIGH)
    rsquare = rsquare.clip(lower=0.0, upper=1.0)
    return slope, rsquare, resid


def _compute_factor_series(df: pd.DataFrame) -> dict[str, pd.Series]:
    """算全 30 因子的完整时间序列(每族 Series · 取末行 = as-of)· 不可变(不改入参)."""
    work = df.reset_index(drop=True)  # 解耦 caller index · 不 mutate 原 df
    high = work["high"].astype(float)
    low = work["low"].astype(float)
    close = work["close"].astype(float)
    volume = work["volume"].astype(float)

    out: dict[str, pd.Series] = {}

    log_vol = np.log(volume + 1.0)
    prev_close = close.shift(1)
    pct_chg = close / prev_close  # 价变比(CORD)
    # CORD: Qlib 原式 Corr(close/Ref(close,1), Log(volume/Ref(volume,1)+1), d) ·
    # +1 在 log 内 = Qlib 忠实(防 log(0)·corr 平移不变 offset 抵消)· 核 WebFetch raw loader.py · 勿"修"
    vol_chg = np.log(volume / volume.shift(1) + 1.0)  # 量变 log(CORD)
    up = (close > prev_close).astype(float)
    down = (close < prev_close).astype(float)
    weighted_vol = (close / prev_close - 1.0).abs() * volume  # 波动加权量(WVMA)

    # ── 核心 6 族 + BETA × [20/30/60] ──
    for d in WINDOWS:
        out[f"ROC{d}"] = close.shift(d) / close
        out[f"MA{d}"] = close.rolling(d).mean() / close
        out[f"STD{d}"] = close.rolling(d).std() / close
        out[f"CORR{d}"] = close.rolling(d).corr(log_vol)
        slope, rsquare, resid = _rolling_ols(close, d)
        out[f"BETA{d}"] = slope / close
        out[f"RSQR{d}"] = rsquare
        out[f"RESI{d}"] = resid / close

    # ── 60 窗补充族 ──
    d = 60
    min_low = low.rolling(d).min()
    max_high = high.rolling(d).max()
    out["MAX60"] = max_high / close
    out["MIN60"] = min_low / close
    out["RSV60"] = (close - min_low) / (max_high - min_low + _EPS)
    out["WVMA60"] = weighted_vol.rolling(d).std() / (weighted_vol.rolling(d).mean() + _EPS)
    out["VSTD60"] = volume.rolling(d).std() / (volume + _EPS)
    out["CNTD60"] = up.rolling(d).mean() - down.rolling(d).mean()
    out["CORD60"] = pct_chg.rolling(d).corr(vol_chg)
    out["QTLU60"] = close.rolling(d).quantile(0.8) / close
    out["QTLD60"] = close.rolling(d).quantile(0.2) / close

    return out


def compute_alpha158_subset(ohlcv: pd.DataFrame) -> dict[str, float | None]:
    """从 OHLCV 历史算 Alpha158 子集(30 因子)的 as-of(末行)值.

    Args:
        ohlcv: DataFrame · 必含列 open/high/low/close/volume(amount 可选 · 忽略)·
               **按 trade_date 升序**(oldest first · 最后一行 = as-of 当前 point-in-time)。

    Returns:
        dict{factor_name: float | None} · None = 历史不足窗口 / 停牌 NaN / 除零守卫 ·
        值已 round 6 位 + 滤 NaN/inf(JSON-safe · informational 喂 LLM)。

    Raises:
        ValueError: 缺必需列。

    point-in-time:rolling 只用截止当前行历史 → 天然规避 look-ahead(核心优势)。
    """
    missing = [c for c in _REQUIRED_COLUMNS if c not in ohlcv.columns]
    if missing:
        raise ValueError(f"alpha158: missing required columns: {missing}")

    if len(ohlcv) == 0:
        return dict.fromkeys(FACTOR_NAMES, None)

    series_map = _compute_factor_series(ohlcv)
    return {name: _last(series_map[name]) for name in FACTOR_NAMES}
