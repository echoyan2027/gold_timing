"""v3.3 短线择时指数 0-100

设计原则（与基本面强度指数完全独立）：
- 时间尺度：1-60 日（短线择时）
- 输出：0-100 综合指数（高=短期趋势向上，低=短期趋势向下）
- 用途：与基本面指数做 2×2 决策矩阵

5 个核心指标（各占 1/5）：
1. 趋势强度（z-score）—— 价格相对 MA60 的位置
2. 动量（20 日 ROI）—— 短期涨跌幅
3. 超买超卖（RSI 14）—— 经典反转信号
4. 动态最大回撤（60 日窗口）—— 距近期高点的回撤幅度
5. 连续涨/跌天数（streak）—— 反映短期趋势的连续性

输出：
{
    "index": Series 0-100 短线择时指数,
    "components": dict 5 个指标分位,
    "weights": dict 各指标权重,
    "current": dict 最新一日状态,
}
"""
import pandas as pd
import numpy as np


# ============== 工具 ==============
def add_technical_columns(df: pd.DataFrame) -> pd.DataFrame:
    """加入 5 个技术指标列（每个独立标准化到 0-100）"""
    out = df.copy()
    if "GC" not in out.columns:
        return out

    # 1. 趋势强度：价格相对 MA60 的 z-score（标准化成 0-100）
    ma60 = out["GC"].rolling(60).mean()
    std60 = out["GC"].rolling(60).std()
    z = (out["GC"] - ma60) / std60
    # z 通常在 [-3, +3]，映射到 [0, 100]
    out["tech_trend"] = ((z + 3) / 6 * 100).clip(0, 100)

    # 2. 动量：20 日 ROI（标准化到 0-100）
    roi_20 = out["GC"].pct_change(20)
    # ROI 通常在 [-10%, +10%]，标准化
    out["tech_momentum"] = ((roi_20 + 0.10) / 0.20 * 100).clip(0, 100)

    # 3. RSI 14（已经在 0-100 范围，直接用）
    delta = out["GC"].diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(14).mean()
    avg_loss = loss.rolling(14).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - 100 / (1 + rs)
    out["tech_rsi"] = rsi

    # 4. 动态最大回撤：当前价格距 60 日最高点的回撤
    #    创新高时 = 0 → 100（最强）；回撤 30% 时 = -30% → 0（最弱）
    rolling_max_60 = out["GC"].rolling(60).max()
    current_drawdown = (out["GC"] - rolling_max_60) / rolling_max_60
    # current_drawdown ∈ [-30%, 0]
    out["tech_drawdown"] = ((current_drawdown + 0.30) / 0.30 * 100).clip(0, 100)

    # 5. 连续涨/跌天数（streak）
    #    +N 表示连续 N 天上涨；-N 表示连续 N 天下跌
    sign = (out["GC"].diff() > 0).astype(int) - (out["GC"].diff() < 0).astype(int)
    # 用 groupby + cumsum 算 streak（按 sign 是否变化分组）
    # 第一行 diff 是 NaN，置 0
    sign.iloc[0] = 0
    group = (sign != sign.shift()).cumsum()
    streak = sign.groupby(group).cumsum()
    streak = streak.where(sign != 0, 0)
    # streak ∈ [-10, +10] 标准化到 [0, 100]
    out["tech_streak"] = ((streak + 10) / 20 * 100).clip(0, 100)

    return out


# ============== 档位判定 ==============
# v3.3.1：action 改为中性状态描述，与基本面强度指数保持一致的表述口径
TIMING_BANDS = [
    (0,   20,  "极弱",    "短期极弱 · 趋势延续风险高", "trend_down"),
    (20,  40,  "偏弱",    "短期偏弱 · 趋势延续风险高", "trend_down"),
    (40,  60,  "震荡",    "短期震荡 · 无方向信号",     "hold"),
    (60,  80,  "偏强",    "短期偏强 · 动量延续占优",   "trend_up"),
    (80,  101, "极强",    "短期极强 · 警惕涨幅收敛",   "trend_up"),
]

TIMING_BAND_COLORS = {
    "trend_down": "#dc3545",
    "hold": "#ffc107",
    "trend_up": "#28a745",
}


def _timing_band(score: float) -> dict:
    if score is None or np.isnan(score):
        return {"label": "—", "action": "—", "signal": "—", "color": "#999", "range": "—"}
    for low, high, label, action, signal in TIMING_BANDS:
        if low <= score < high:
            return {
                "label": label,
                "action": action,
                "signal": signal,
                "color": TIMING_BAND_COLORS[signal],
                "range": f"{low}-{high}" if high < 101 else "80-100",
            }
    return {"label": "—", "action": "—", "signal": "—", "color": "#999", "range": "—"}


# ============== 核心 ==============
def calc_timing(df: pd.DataFrame) -> dict:
    """计算短线择时指数 0-100（v3.3 新增）

    5 个技术指标等权加权（各 1/5）：
    - 趋势强度（z-score）：价格相对 MA60 偏离几个标准差
    - 动量（20 日 ROI）：短期涨跌幅
    - RSI 14：经典超买超卖指标
    - 动态最大回撤（60 日）：距近期高点的回撤
    - 连续涨/跌天数：短期趋势的连续性

    Returns:
        {
            "index": Series 0-100 短线择时指数,
            "components": dict 5 个指标分位,
            "weights": dict 各指标权重,
            "current": dict 最新一日状态,
        }
    """
    df_ext = add_technical_columns(df)

    components = {
        "趋势（z-score）":       df_ext["tech_trend"],
        "动量（20 日 ROI）":     df_ext["tech_momentum"],
        "RSI 14":               df_ext["tech_rsi"],
        "动态最大回撤（60 日）": df_ext["tech_drawdown"],
        "连续涨/跌天数":        df_ext["tech_streak"],
    }

    # 等权（各 1/5）
    weights = {name: 1/5 for name in components}

    # 加权平均
    timing = pd.Series(0.0, index=df.index)
    used = pd.Series(0.0, index=df.index)
    for name, w in weights.items():
        cs = components[name].fillna(0)
        timing = timing + cs * w
        used = used + components[name].notna().astype(float) * w

    timing = (timing / used.replace(0, np.nan)).clip(0, 100)

    # 当前状态
    if len(timing) > 0 and not timing.iloc[-1:].isna().all():
        cur_score = float(timing.iloc[-1])
        cur_band = _timing_band(cur_score)
        cur_components = {
            name: float(c.iloc[-1])
            for name, c in components.items()
            if not c.iloc[-1:].isna().all()
        }
    else:
        cur_score = None
        cur_band = _timing_band(None)
        cur_components = {}

    return {
        "index": timing,
        "components": components,
        "weights": weights,
        "current": {
            "score": cur_score,
            "band": cur_band,
            "components": cur_components,
            "date": df.index[-1].date(),
        },
    }


if __name__ == "__main__":
    from data_loader import load_data
    df, _ = load_data(force_refresh=False)
    result = calc_timing(df)

    print("=" * 60)
    print("v3.3 短线择时指数（5 指标）")
    print("=" * 60)
    cur = result["current"]
    print(f"日期: {cur['date']}")
    print(f"择时分: {cur['score']:.2f} / 100" if cur['score'] else "无数据")
    print(f"档位: {cur['band']['label']} ({cur['band']['range']})")
    print(f"行动: {cur['band']['action']}")
    print()
    print("5 个指标贡献明细（各 20%）：")
    for name, comp in cur["components"].items():
        bar = "█" * int(comp / 4)
        print(f"  {name:<25} {comp:>6.2f}  {bar}")
    print()
    print(f"指数非空数: {result['index'].notna().sum()}")
    print(f"指数范围: [{result['index'].min():.1f}, {result['index'].max():.1f}]")