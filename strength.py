"""v3.4 黄金市场强度指数 0-100

设计：连续指数，刻画"黄金当前相对强度"（宏观环境 + 相对定价的合成）
- 0   = 极弱：宏观压制 + 黄金相对其他资产便宜
- 100 = 极强：宏观有利 + 黄金相对其他资产强势
- 50  = 中性

⚠️ 命名沿革：v1~v3.3 曾叫"情绪指数"。因实测（2018 至今）显示各档位后续表现
   呈**动量逻辑**（高分→后续偏涨）而非逆向情绪逻辑，"情绪"一词会误导使用者，
   v3.4 起改称"市场强度指数"——只描述强弱，不预设高低=好坏。

维度结构（v3.2.1 起）：
- 3 大维度（利率定价线 A / 美元定价线 B / 相对定价线 G）各占 1/3
- 类内平分到每个指标
- 显式标注方向语义（正向=绿 / 负向=红）
- 计分：50（中性基准）+ Σ(热分 − 50) × 权重　→　正向加分 / 负向减分

计算流程：
1. 每个指标按 lookback_years（默认 3 年，v3.10 起）滚动分位 → 标准化 0-100
2. 按"对黄金的方向"映射成"利多热分"（0-100，高=热 或 高=冷 反转）
3. 按维度分组（A/B/G），每个维度内平分权重
4. 50 基准 + 净推动 → 市场强度指数 + 各维度强度指数
"""
import pandas as pd
import numpy as np

import gold_config as C


# ============== 工具 ==============
def add_composite_columns(df: pd.DataFrame) -> pd.DataFrame:
    """加入复合指标列（不动原 df）"""
    out = df.copy()
    if "US10Y" in out.columns and "US2Y" in out.columns:
        out["spread_10y_2y"] = out["US10Y"] - out["US2Y"]
    if "US30Y" in out.columns and "US10Y" in out.columns:
        out["term_premium_30y10y"] = out["US30Y"] - out["US10Y"]
    if "GC" in out.columns and "SP500" in out.columns:
        out["gold_sp500"] = out["GC"] / out["SP500"] * 100
    if "GC" in out.columns and "CU" in out.columns:
        out["gold_copper"] = out["GC"] / out["CU"]
    if "GC" in out.columns and "WTI" in out.columns:
        out["gold_oil"] = out["GC"] / out["WTI"]
    return out


def _rolling_pct(series: pd.Series, lookback: int, min_periods: int = None) -> pd.Series:
    """滚动分位 0-100（无前视偏差）

    如果 lookback 是 None（= "全样本"）或 >= 数据长度，fallback 到全样本分位（expanding）
    """
    n = len(series)

    # Fallback：lookback 超过数据长度或 None 时用全样本
    if lookback is None or lookback >= n:
        def _rank_full(arr):
            valid = arr[~np.isnan(arr)]
            if len(valid) < 10:
                return np.nan
            return (valid < arr[-1]).mean() * 100
        return series.expanding(min_periods=10).apply(_rank_full, raw=True)

    if min_periods is None:
        min_periods = lookback

    def _rank(arr):
        if np.isnan(arr[-1]):
            return np.nan
        valid = arr[~np.isnan(arr)]
        if len(valid) < lookback * 0.9:
            return np.nan
        return (valid < arr[-1]).mean() * 100

    return series.rolling(lookback, min_periods=min_periods).apply(_rank, raw=True)


def _strength_band(score: float) -> dict:
    """强度分 → 档位"""
    if score is None or np.isnan(score):
        return {"label": "—", "action": "—", "color": "#999", "range": "—"}
    for low, high, label, action, signal, color in C.STRENGTH_BANDS:
        if low <= score < high:
            return {
                "label": label,
                "action": action,
                "signal": signal,
                "color": color,
                "range": f"{low}-{high}" if high < 101 else "80-100",
            }
    return {"label": "—", "action": "—", "signal": "—", "color": "#999", "range": "—"}


# ============== 维度方向语义工具 ==============
def _direction_to_hot_score(pct: pd.Series, direction: str) -> tuple:
    """根据方向把原始分位转成"利多分位" + 方向标签

    direction 语义：
      high_is_hot  = 指标高 → 黄金"强度热"（分位直接用，标 positive 绿）
      high_is_cold = 指标高 → 黄金"强度冷"（100-分位 反转，标 negative 红）
      low_is_hot   = 指标低 → 黄金"强度热"（100-分位 反转，标 negative 红）
    """
    if direction == "high_is_hot":
        return pct, "positive"
    else:
        return 100 - pct, "negative"


# ============== 核心 ==============
def calc_strength(df: pd.DataFrame, lookback_years: int = None) -> dict:
    """计算黄金市场强度指数 0-100（v3.2.1 三维度版 + 可切换分位窗口）

    Args:
        df: 宽表 DataFrame
        lookback_years: 滚动分位窗口年数（3/5/10/20），None = 用 config 默认值
                       数据只有 13.8 年，>13 年会自动 fallback 到全样本（expanding）

    v3.2.1 权重规则：
    - 3 大维度（利率定价线 A / 美元定价线 B / 相对定价线 G）各占 1/3
    - 每个维度内的指标平分该维度的权重
    - 显式标注每个指标的方向语义（正向/负向）供 UI 颜色区分

    Returns:
        {
            "index": Series 0-100 市场强度指数,
            "components": dict 每个指标的利多分位 0-100,
            "weights": dict 每个指标的归一化权重,
            "directions": dict 每个指标的方向（positive/negative）,
            "dim_index": dict 各维度强度指数 Series 0-100,
            "dim_components": dict 各维度内指标分位 dict,
            "dim_weights": dict 各维度内指标权重 dict,
            "current": dict 最新一日的状态（含 lookback_years）,
        }
    """
    df_ext = add_composite_columns(df)
    if lookback_years is None:
        lookback_years = C.STRENGTH_LOOKBACK_DEFAULT
    # "全样本" 模式：lookback=None（expanding 全历史分位）
    if isinstance(lookback_years, str) and lookback_years == "全样本":
        lookback = None
    else:
        lookback = int(lookback_years) * 252

    # 1. 按维度分组（STRENGTH_CONFIG 格式 v3.2.1: key, direction, dim_code, name, desc）
    dim_groups = {"A": [], "B": [], "G": []}
    for entry in C.STRENGTH_CONFIG:
        key, direction, dim_code, name, _desc = entry
        if key not in df_ext.columns:
            continue
        dim_groups[dim_code].append((key, direction, name))

    # 2. 计算每个指标的"利多分位" + 方向 + 权重
    components = {}     # name → 利多分位 Series
    directions = {}    # name → "positive" / "negative"
    weights = {}        # name → 综合权重

    dim_components = {}  # dim_code → {name: 分位 Series}
    dim_weights = {}     # dim_code → {name: 维度内权重}

    for dim_code, entries in dim_groups.items():
        if not entries:
            continue
        dim_info = C.STRENGTH_DIMENSIONS[dim_code]
        dim_weight = dim_info["weight"]
        n = len(entries)
        per_indicator = dim_weight / n  # 类内平分

        dim_components[dim_code] = {}
        dim_weights[dim_code] = {}

        for key, direction, name in entries:
            pct = _rolling_pct(df_ext[key], lookback)
            hot_score, dir_label = _direction_to_hot_score(pct, direction)

            components[name] = hot_score
            directions[name] = dir_label
            weights[name] = per_indicator
            dim_components[dim_code][name] = hot_score
            dim_weights[dim_code][name] = per_indicator

    # 3. 归一化（理论上已经和=1，但保留防御性归一化）
    total = sum(weights.values())
    if total > 0:
        weights = {k: v / total for k, v in weights.items()}

    # 4. 市场强度指数 = 50（中性基准）+ Σ 各指标净推动
    #
    #    净推动 net = (热分 − 50) × 权重
    #      · 正向指标（high_is_hot）：价格分位 > 50 → 热分 > 50 → net > 0 → 推高强度
    #      · 负向指标（high_is_cold）：价格分位 > 50 → 热分 < 50 → net < 0 → 拖累强度
    #
    #    ⚠️ 与旧写法「Σ(热分×权重)/Σ权重」数学完全等价：
    #        50 + [Σ(hot·w) − 50·Σw]/Σw = Σ(hot·w)/Σw
    #    但新写法把「谁在加分 / 谁在减分」直接暴露出来，UI 不用再靠"负向"标签解释
    strength = pd.Series(50.0, index=df.index)
    weights_used = pd.Series(0.0, index=df.index)
    net_contributions = {}   # name → Series 净推动（正=推高，负=拖累）

    for name, weight in weights.items():
        cs = components[name]
        net = (cs - 50) * weight
        net_contributions[name] = net
        strength = strength + net.fillna(0)
        weights_used = weights_used + cs.notna().astype(float) * weight

    # 有效权重归一化（部分指标缺数据时保持与旧实现一致）
    strength = 50 + (strength - 50) / weights_used.replace(0, np.nan)
    strength = strength.clip(0, 100)

    # 5. 各维度强度指数（每个维度归一化到 0-100）
    dim_index = {}
    for dim_code, entries in dim_groups.items():
        if not entries:
            continue
        per_n = 1.0 / len(entries)  # 维度内归一化
        dim_score = pd.Series(0.0, index=df.index)
        dim_valid = pd.Series(0.0, index=df.index)

        for key, direction, name in entries:
            cs = components[name].fillna(0)
            dim_score = dim_score + cs * per_n
            dim_valid = dim_valid + components[name].notna().astype(float) * per_n

        dim_score = (dim_score / dim_valid.replace(0, np.nan)).clip(0, 100)
        dim_index[dim_code] = dim_score

    # 6. 当前状态
    if len(strength) > 0 and not strength.iloc[-1:].isna().all():
        cur_score = float(strength.iloc[-1])
        cur_band = _strength_band(cur_score)
        cur_components = {
            n: float(c.iloc[-1])
            for n, c in components.items()
            if not c.iloc[-1:].isna().all()
        }
        cur_dimensions = {}
        for dim_code, entries in dim_groups.items():
            if not entries:
                continue
            dim_info = C.STRENGTH_DIMENSIONS[dim_code]
            dim_idx_series = dim_index[dim_code]
            if dim_idx_series.iloc[-1:].isna().all():
                dim_cur_score = None
            else:
                dim_cur_score = float(dim_idx_series.iloc[-1])
            dim_cur_band = _strength_band(dim_cur_score)
            dim_cur_components = {
                name: float(dim_components[dim_code][name].iloc[-1])
                for _, _, name in entries
                if not dim_components[dim_code][name].iloc[-1:].isna().all()
            }
            cur_dimensions[dim_code] = {
                "name": dim_info["name"],
                "weight": dim_info["weight"],
                "color": dim_info["color"],
                "desc": dim_info["desc"],
                "score": dim_cur_score,
                "band": dim_cur_band,
                "components": dim_cur_components,
                "weights": dim_weights[dim_code],
            }
    else:
        cur_score = None
        cur_band = _strength_band(None)
        cur_components = {}
        cur_dimensions = {}

    return {
        "index": strength,
        "components": components,
        "weights": weights,
        "directions": directions,
        "net_contributions": net_contributions,
        "dim_index": dim_index,
        "dim_components": dim_components,
        "dim_weights": dim_weights,
        "current": {
            "score": cur_score,
            "band": cur_band,
            "components": cur_components,
            "directions": directions,
            "net_contributions": {
                name: (float(net.iloc[-1]) if not net.iloc[-1:].isna().all() else None)
                for name, net in net_contributions.items()
            },
            "dimensions": cur_dimensions,
            "date": df.index[-1].date(),
            "lookback_years": lookback_years,
        },
    }


if __name__ == "__main__":
    from data_loader import load_data
    df, _ = load_data(force_refresh=False)
    result = calc_strength(df)

    print("=" * 60)
    print("v3.2.1 黄金市场强度指数（三维度版）")
    print("=" * 60)
    cur = result["current"]
    print(f"日期: {cur['date']}")
    print(f"综合强度分: {cur['score']:.2f} / 100" if cur['score'] else "无数据")
    print(f"档位: {cur['band']['label']} ({cur['band']['range']})")
    print(f"行动: {cur['band']['action']}")
    print()
    print("=" * 60)
    print("三维度强度")
    print("=" * 60)
    for dim_code in ["A", "B", "G"]:
        d = cur["dimensions"].get(dim_code)
        if not d:
            continue
        print(f"\n[{dim_code}] {d['name']}（权重 {d['weight']*100:.1f}%）")
        if d["score"] is not None:
            print(f"  维度强度分: {d['score']:.2f} → {d['band']['label']}")
        else:
            print(f"  维度强度分: 无数据")
        for name, comp in d["components"].items():
            direction = cur["directions"].get(name, "?")
            dir_label = "🟢 正向" if direction == "positive" else "🔴 负向"
            print(f"    {name:<18} {dir_label}  分位 {comp:>5.1f}")

    print()
    print("=" * 60)
    print("指标明细（净推动：正=推高强度，负=拖累强度）")
    print("=" * 60)
    nets = cur.get("net_contributions", {})
    rows = []
    for name, comp in cur["components"].items():
        rows.append((name, comp, result["weights"][name], nets.get(name)))
    rows.sort(key=lambda r: (r[3] is None, -(r[3] or 0)))
    for name, comp, weight, net in rows:
        arrow = "↑ 推高" if (net or 0) > 0 else ("↓ 拖累" if (net or 0) < 0 else "— 中性")
        net_str = f"{net:+.2f}" if net is not None else "N/A"
        print(f"  {name:<20} 热分 {comp:>5.1f}  权重 {weight*100:>5.1f}%  净推动 {net_str:>7}  {arrow}")

    print()
    print(f"50（中性基准） + Σ净推动 = {cur['score']:.2f}")
    print(f"指数非空数: {result['index'].notna().sum()}")
    print(f"指数范围: [{result['index'].min():.1f}, {result['index'].max():.1f}]")