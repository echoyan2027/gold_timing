"""gold-dashboard v3.12 · 双视图面板 + 交易信号执行层 + 回测可视化

v3.12 变更（2026-12-11）：规则级改动——取消固定止盈 +5%
- strategy.py 的 STRATEGY_PARAMS["take_profit"] 由 0.05 改为 None（不设固定止盈）；
  退出只由「初始止损 −5% / 移动止损（+2% 触发、−2% 跟踪）/ 持有上限 60 日」决定
- 起因（research/step27_env_split_diag.py）：强环境 109 笔离场后 40 日金价仍涨 2.24%，
  止盈离场的 50 笔之后 60 日再涨 3.63% → +5% 固定止盈在砍右尾，不是在控风险
- 依据 research/step29~step32（严格前推 + 三重排除检验）：
  · 全样本：年化 8.48% → 14.30%，夏普 0.936 → 1.391，回撤 −18.60% → −18.55%（不变），
    胜率 80.47% → 80.31%（不变），盈亏比 2.88 → 4.19，在场 37.6% → 45.0%
  · 严格前推（训练期选规则 → 测试期检验）：样本外年化 8.39% → 12.54%，
    回撤 −18.60% → −17.24%（更小），Bootstrap 年化差 95% CI [+1.88%, +6.59%]，P(>0)=100%
  · 排除「暴露漂移」：只放宽持有上限 +0.43pp、只放宽跟踪回撤 −1.92pp、只放宽止损 −1.29pp，
    全部变差 —— 只有取消止盈单调变好
  · 排除「只在牛市有效」：剔除买入持有年化 >15% 的年份后，年化 1.17% → 2.39%，回撤更小
  · 排除「变相持有」：相对买入持有的年化 α 4.22% → 7.44%，BH 暴露 β 仅 0.31 → 0.39
- **用户设想的「环境再细分」经检验不成立**：S 分档 / S 动量分档的年化都低于「强环境统一放宽」
  1.62pp，全局统一放宽又优于强环境统一放宽 → 环境二分已够用，分层无收益，不落地
- 面板同步：规则说明、持仓卡（无固定止盈，展示移动止损线）、出场原因分布（不再有「止盈」一类）
- 研究脚本 step27~step32 已显式钉住 v3.11 基线（take_profit=0.05），历史结论仍可复现

v3.11 变更（2026-12-05）：口径修正——强度指数有效成分门槛 5/7 → 7/7
- strategy.py 的 STRATEGY_PARAMS["min_valid_dims"] 由 5 改为 7：要求 7 个强度成分全部齐备才出信号
- 起因：1987-2002 那 15 年缺金/油比（WTI 1999-08 才有）与金/铜比（CU 1988-12 才有），
  跑的是「只有 5-6 个成分的另一个指数」（step21 已量化：1990 年 DXY 实际权重 42.9%）
- 依据 research/step26_valid_dims_oos.py：
  · 2005 之后（数据完整）门槛 5 与 7 的笔数/胜率/年化**逐块完全相同**（5/5 块）→ 未来收益零影响
  · 完整区间（2002-07-23 后）127 笔 / 80.31% 全等，夏普差 −0.019
  · 残缺期（1987-2002）门槛 5 的 56 笔：胜率 64.29% / 年化 1.34% / 夏普 0.192，明显更差
  · 样本外 2000-2026 门槛 7 劣于门槛 5（Calmar −0.040、0/6 块更优），
    劣势**全部**来自 2000-2002 残缺期那 9 笔恰好赚钱的交易
- **这不是收益优化，是口径修正**：全样本夏普 0.667→0.931 的提升 100% 来自剔除残缺期，
  不代表策略变好；落地理由是回测不再混入另一个指数，跨度 39.3 年 → 24.4 年
- 落地后回测口径：127 笔 / 胜率 80.31% / 年化 8.36% / 夏普 0.931 / 回撤 −18.60% / 在场 37.4%
- 当前持仓不受影响（2026-11-18 信号 / 11-19 入场 @ 3627.80）

v3.10 变更（2026-12-05）：规则级改动——强度指数分位窗口 5 年 → 3 年
- strategy.py 的 STRATEGY_PARAMS["lookback_years"] 与 gold_config.STRENGTH_LOOKBACK_DEFAULT
  同步由 5 改为 3（面板顶部强度分与策略回测口径必须同源，两处一起改）
- 依据 research/step25_lookback_oos.py 严格前推（7 个 5 年块、测试块 = 第 2~7 块、embargo 60 日）：
  固定 3 年样本外（2000-2026）Calmar 0.439 / 夏普 0.939 / 回撤 −18.60%，
  固定 5 年 0.417 / 0.899 / −18.60% —— 三项均不劣，逐块 4/6 更优、1 平、1 差。
  候选窗口只有 3 个（3/5/10），无多重比较问题；当前持仓不受影响。
- 诚实标注：夏普 +0.040 约等于 step23 实测权重扰动噪音 std（0.035~0.052）的一个标准差，不称显著
- 同时被 step21~24 证伪的方向（不落地）：权重层无空间、构造缺陷「修复」负面、
  入场参数重标定前推 0/6 块优于固定基线

v3.9 变更（2026-12-05）：规则级改动——出场加入移动止损
- strategy.py 出场规则新增移动止损：浮盈达到 +2% 后，止损线每日上移到「当日收盘价 ×(1−2%)」，
  只上移不下移；止盈 +5% / 初始止损 −5% / 持有上限 60 日不变
- 依据 research/step18_structural.py + step19_trail_validate.py：
  细网格 30 组里 17 组「胜率/年化/夏普/回撤」四项同时优于无移动止损的旧规则；
  胜率差 +11.7pp（bootstrap CI [+1.2pp, +22.3pp] 不含 0）；
  固定参数样本外 1995-2026 年化 6.19% / 夏普 0.752 / 回撤 −18.6%，旧规则 5.68% / 0.661 / −25.2%
- 持仓卡片与规则说明同步展示移动止损状态；信号图与出场原因表新增「移动止损」一类
- 研究脚本 step16/step17/step18/step19 已显式关闭移动止损，历史结论仍可复现

v3.8 变更（2026-12-05）：
- 交易信号 tab 末尾新增「回测表现与信号标注」板块：净值曲线（策略 vs 买入持有 + 回撤）、
  历史买卖信号标注（金价 + 入场/出场标记 + 持仓底纹）、最新信号竖线标注、分年收益柱状图、
  细分维度（出场原因 / 成本敏感性 / 分支 / 分窗口）
- 新增 backtest.py：回测评估计算层，与 strategy.py 分工明确（strategy 管信号与撮合，
  backtest 管净值与细分统计），research/step15_panel_backtest.py 已改为复用本模块
- 所有数字动态生成；回测口径（窗口起点、在场分母、成交假设）在板块内显式标注

v3.7 重大变更（2026-11-28）：
- 新增第三个 tab「🎯 交易信号」：把 2026-11 双指数策略回测得出的简洁交易规则
  做成面板内的可执行跟踪（当前状态 / 固定规则文案 / 持仓跟踪 / 近期交易记录）
- 新增 strategy.py：信号口径与 research/step10_strategy.py 完全同源
  （强环境 S>50 → 择时回落 ~50 买；弱环境 S<50 → 择时回落 ~20 买；
   次日收盘入场；止盈 +5% / 止损 −5% / 持有上限 60 日 / 持仓不重复建仓）
- 该 tab 只展示执行信息，不承载统计检验（置信区间、随机对照等不进面板）
- 策略固定使用 5 年强度窗口（回测口径），不随 tab1 的窗口选择变化

v3.6 重大变更（2026-11-11）：
- 数据源全面重构：东财 push2his / datacenter 被限流（RemoteDisconnected）后，
  主源换成新浪外盘日K + 新浪美股 + 东财数据中心（美债）+ frankfurter(ECB) 合成 DXY
- **逐指标独立取数**：每个指标各有候选源链；某个指标全挂只影响它自己，
  自动沿用缓存旧值并标 stale，不再整批刷新失败
- 拉取失败必须显式可见：写 meta.json，页面显示数据源 / 失败原因 / 沿用旧值的指标
- 合并策略改为「当前缓存做 base + 新源只补增量」→ 历史序列一动不动，接缝差异≈0
- 恒生 connector 仍下线；恒生重连后自动优先使用（已改为绝对路径调用，不依赖进程 PATH）
- 10Y TIPS 无免费数据源，保留恒生归档值并明确标注「已停更」

v3.5 重大变更（2026-11-03）：
- 数据源换成 akshare：账号内 connector__hengsheng__fetch_macro 已下线，改用多源回退
  （恒生 → akshare → 本地缓存），恒生重连后自动优先使用
- 拉取失败不再静默吞掉：错误写入 meta.json，页面「数据自动更新状态」区显示数据源与原因
- 「立即刷新」按钮带真实反馈（成功/失败提示 + 时间戳更新）
- 指标明细表新增「更新至」「来源」两列，标注归档延续值（如 10Y TIPS 已停更）
- 面板历史从 2013 扩展到 1970（恒生归档 + akshare 增量合并）

v3.4 重大变更：
- "情绪指数"改名"市场强度指数"（实测呈动量逻辑，"情绪"会误导逆向解读）
- 档位名统一：极弱 / 偏弱 / 中性 / 偏强 / 极强
- 档位 action 全部中性化（只描述状态，不承载买卖指令）
- 计分改为 50 基准加减分，UI 显式展示各指标净推动
- 新增：各档位历史表现表、3×3 双指数组合胜率矩阵、两个指数综合运用说明

v3.3 重大变更：
- 双 tab 切换：基本面强度指数 / 短线择时指数（互不干扰）
- 短线择时 5 个指标（趋势 z-score / 20 日 ROI / RSI 14 / 动态最大回撤 / 连续涨/跌天数）
- 基本面 × 择时 3×3 决策矩阵（操作建议）
- 历史走势图可切换时间区间（择时 tab）

结构（外层公共 + 3 个 tab）：
外层：标题、数据源、综合信息卡片、数据状态
tab1：基本面强度指数（窗口选择 / 大圆盘 / 窗口对比 / 三维度 / 指标贡献 / 历史走势）
tab2：短线择时指数（5 指标 / 决策矩阵 / 历史走势 + 时间区间选择）
tab3：交易信号（当前状态卡 / 固定规则 / 持仓跟踪 / 近期交易记录 / 回测表现与信号标注）
"""
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, timedelta

from data_loader import load_data
from indicators import calc_all
from strength import _strength_band, calc_strength, add_composite_columns
from timing import calc_timing
from strategy import calc_strategy, RULE_TEXT, STRATEGY_PARAMS
from backtest import build_backtest, slice_equity
import gold_config as C


# ============== 页面配置 ==============
st.set_page_config(
    page_title="黄金观测面板 v3.12",
    page_icon="🟡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown("""
<style>
    .block-container { padding-top: 1.5rem; padding-bottom: 1rem; }
    .gauge-box {
        background: linear-gradient(135deg, #fff8e1 0%, #ffecb3 100%);
        padding: 2rem;
        border-radius: 1rem;
        text-align: center;
        border: 2px solid #ffc107;
    }
    .gauge-score {
        font-size: 4.5rem;
        font-weight: bold;
        line-height: 1;
        margin: 0.5rem 0;
    }
    .timing-box {
        background: linear-gradient(135deg, #e3f2fd 0%, #bbdefb 100%);
        padding: 1.5rem;
        border-radius: 1rem;
        text-align: center;
        border: 3px solid #1976d2;
    }
    .timing-score {
        font-size: 3.5rem;
        font-weight: bold;
        line-height: 1;
        margin: 0.3rem 0;
    }
    .dim-card {
        padding: 1.2rem;
        border-radius: 0.8rem;
        text-align: center;
        margin-bottom: 0.5rem;
    }
    .dim-card-score {
        font-size: 2.6rem;
        font-weight: bold;
        line-height: 1;
        margin: 0.4rem 0;
    }
    .dim-name {
        font-size: 1.05rem;
        font-weight: 600;
        margin-bottom: 0.3rem;
    }
    .dim-weight {
        font-size: 0.85rem;
        color: #888;
        margin-bottom: 0.5rem;
    }
    .dim-band {
        font-size: 1.05rem;
        font-weight: 600;
        margin-top: 0.3rem;
    }
    .dim-action {
        font-size: 0.85rem;
        color: #555;
        margin-top: 0.2rem;
    }
    .ind-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 0.35rem 0.6rem;
        margin: 0.15rem 0;
        border-radius: 0.4rem;
        font-size: 0.85rem;
    }
    .ind-row-positive {
        background: rgba(40, 167, 69, 0.08);
        border-left: 3px solid #28a745;
    }
    .ind-row-negative {
        background: rgba(220, 53, 69, 0.08);
        border-left: 3px solid #dc3545;
    }
    .ind-name { flex-grow: 1; }
    .ind-pct { font-weight: 600; min-width: 50px; text-align: right; }
    .ind-weight { color: #888; min-width: 50px; text-align: right; font-size: 0.8rem; }
    .ind-dir {
        min-width: 32px;
        text-align: center;
        font-size: 0.95rem;
    }
</style>
""", unsafe_allow_html=True)


# ============== 数据加载（df 缓存 1 小时，strength 按 lookback 自动缓存） ==============
def _rule_fp() -> str:
    """规则参数指纹。

    st.cache_data 的缓存键只覆盖「被装饰函数的参数 + 自身源码」，不追踪它间接依赖的
    模块。STRATEGY_PARAMS 改动后旧缓存仍会被命中，导致 params 缺新字段而 KeyError。
    把指纹作为显式参数传进缓存函数，规则一变缓存自动失效。
    """
    return "|".join(f"{k}={v}" for k, v in sorted(STRATEGY_PARAMS.items()))


@st.cache_data(ttl=3600, show_spinner="正在加载数据...")
def load_data_cached():
    return load_data(force_refresh=False)


@st.cache_data(ttl=3600, show_spinner="正在计算强度指数...")
def calc_strength_cached(df, lookback_years):
    """按 lookback_years 计算 + 缓存（Streamlit 按参数 hash 自动缓存）"""
    return calc_strength(df, lookback_years=lookback_years)


@st.cache_data(ttl=3600, show_spinner="正在计算交易信号...")
def calc_strategy_cached(df, lookback_years, rule_fp):
    """交易规则执行态（信号 / 持仓 / 历史交易序列）；rule_fp 仅作缓存键，不参与计算"""
    return calc_strategy(df, lookback_years=lookback_years)


@st.cache_data(ttl=3600, show_spinner="正在计算回测表现...")
def calc_backtest_cached(df, lookback_years, rule_fp):
    """回测评估态（净值曲线 / 分年 / 分支 / 成本 / 分窗口）；rule_fp 仅作缓存键"""
    return build_backtest(df, lookback_years=lookback_years)


# ============== 回测板块：窗口与格式化工具 ==============
# 历史图 / 回测图共用的时间维度定义（标签 → 年数，None = 全样本）
_WIN_YEARS = {"全样本": None, "近 20 年": 20, "近 10 年": 10, "近 5 年": 5, "近 2 年": 2, "近 1 年": 1}


def _bt_win_start(bt, label):
    """窗口标签 → 起始日期（不早于策略实际活跃起点）"""
    n = _WIN_YEARS.get(label)
    if n is None:
        return bt["window_start"]
    return max(bt["equity"].index[-1] - pd.DateOffset(years=n), bt["window_start"])


def _fmt_df(d, fmts):
    """按列套格式。fmts: {列名: pct|pct_signed|num2|int|days}"""
    out = d.copy()
    for c, f in fmts.items():
        if c not in out.columns:
            continue
        if f == "pct":
            out[c] = out[c].map(lambda v: "-" if pd.isna(v) else f"{v*100:.1f}%")
        elif f == "pct_signed":
            out[c] = out[c].map(lambda v: "-" if pd.isna(v) else f"{v*100:+.2f}%")
        elif f == "num2":
            out[c] = out[c].map(lambda v: "-" if pd.isna(v) else f"{v:.2f}")
        elif f == "int":
            out[c] = out[c].map(lambda v: "-" if pd.isna(v) else f"{int(v)}")
        elif f == "days":
            out[c] = out[c].map(lambda v: "-" if pd.isna(v) else f"{v:.1f} 天")
    return out


# 一次性加载 df + status（不随窗口变化）
df, status = load_data_cached()
data_years = (df.index.max() - df.index.min()).days / 365.25


# ============== 档位历史表现（实测胜率） ==============
def _band_performance_table(index_series, gc_series, bands=None, forward_days_list=(20, 60)):
    """各档位的历史表现：后续 N 日金价均涨 + 上涨概率

    用途：让使用者看到"这个指数到底该怎么用"——
    实测显示各档位后续表现呈动量逻辑（高分→后续偏涨），
    与"强度指数=逆向信号"的直觉相反，所以档位不承载买卖指令。

    Args:
        index_series: 指数时序（0-100）
        gc_series: 黄金价格（用于算前瞻收益）
        bands: 档位配置。兼容两种格式：
               6 元组 (lo, hi, label, action, signal, color)（强度指数档位）
               5 元组 (lo, hi, label, action, signal)（短线择时档位）
               默认用强度指数档位
    """
    if index_series is None or len(index_series) == 0:
        return None
    if bands is None:
        bands = C.STRENGTH_BANDS
    rows = []
    fwd = {fd: gc_series.pct_change(fd).shift(-fd) for fd in forward_days_list}
    # 有效样本 = 指数本身有值的日子（滚动分位窗口不足时为 NaN，不能算进任何档）
    valid = index_series.dropna()
    n_valid = len(valid)
    for band in bands:
        # 兼容 5 元组（择时档位，无 color）与 6 元组（强度档位，含 color）
        lo, hi, label, action, signal = band[:5]
        mask = (index_series >= lo) & (index_series < hi)
        sub = index_series[mask]
        row = {
            "档位": f"{label}（{lo}-{hi if hi < 101 else 100}）",
            "状态描述": action,
            "历史占比": f"{len(sub) / n_valid * 100:.1f}%" if n_valid else "-",
            "样本": len(sub),
        }
        for fd in forward_days_list:
            d = fwd[fd].reindex(sub.index).dropna()
            if len(d) > 0:
                row[f"{fd} 日均涨"] = f"{d.mean() * 100:+.2f}%"
                row[f"{fd} 日上涨概率"] = f"{(d > 0).mean() * 100:.1f}%"
            else:
                row[f"{fd} 日均涨"] = "-"
                row[f"{fd} 日上涨概率"] = "-"
        rows.append(row)
    return pd.DataFrame(rows)


def _band_summary(perf_df, min_samples=20):
    """从档位表现表提取摘要，供动态文案使用

    胜率随滚动分位窗口变化，不能写死"极弱最低、中性最高"这类结论。
    样本量 < min_samples 的档位不参与"最低/最高"判定（单个样本的 0% 没有统计意义）。
    Returns: dict（perf_df 为空时返回 {}）
    """
    if perf_df is None or len(perf_df) == 0:
        return {}

    def _num(v):
        try:
            return float(str(v).replace("%", "").replace("n=", ""))
        except Exception:
            return None

    def _n(v):
        try:
            return int(str(v).replace("n=", "").strip())
        except Exception:
            return 0

    rows = []
    for _, r in perf_df.iterrows():
        rows.append({
            "name": str(r["档位"]).split("（")[0],
            "share": str(r["历史占比"]),
            "n": _n(r.get("样本")),
            "w20": _num(r.get("20 日上涨概率")),
            "w60": _num(r.get("60 日上涨概率")),
        })
    valid60 = [x for x in rows if x["w60"] is not None and x["n"] >= min_samples]
    if not valid60:
        return {"rows": rows, "min_samples": min_samples}
    lo = min(valid60, key=lambda x: x["w60"])
    hi = max(valid60, key=lambda x: x["w60"])
    return {
        "min_name": lo["name"],
        "min60": f"{lo['w60']:.1f}%",
        "max_name": hi["name"],
        "max60": f"{hi['w60']:.1f}%",
        "weak_share": next((x["share"] for x in rows if x["name"] == "偏弱"), "-"),
        "rows": rows,
        "min_samples": min_samples,
    }


def _combo_matrix_table(s_idx, t_idx, gc_series, forward_days=(20, 60)):
    """双指数 3×3 组合胜率矩阵（行=强度指数，列=短线择时指数）

    Returns:
        (胜率表 DataFrame, 均涨表 DataFrame, 样本量 DataFrame)
    """
    if s_idx is None or t_idx is None or len(s_idx) == 0 or len(t_idx) == 0:
        return None, None, None
    common = s_idx.index.intersection(t_idx.index)
    if len(common) < 100:
        return None, None, None
    s_al = s_idx.reindex(common)
    t_al = t_idx.reindex(common)

    # 关键：滚动分位窗口不足时强度指数为 NaN（5 年窗口 = 起始 5 年无值）。
    # NaN 不能归入任何档，必须先剔除，否则会全部落入"中"档并污染整行样本。
    valid = s_al.notna() & t_al.notna()
    s_al = s_al[valid]
    t_al = t_al[valid]
    common = s_al.index
    if len(common) < 100:
        return None, None, None

    # 分档边界与 STRENGTH_BANDS / TIMING_BANDS 对齐：
    # 低 = 分数 < 40，中 = 40 ≤ 分数 < 60，高/强 = 分数 ≥ 60
    s_z = pd.Series(np.where(s_al >= 60, "高", np.where(s_al < 40, "低", "中")), index=common)
    t_z = pd.Series(np.where(t_al >= 60, "强", np.where(t_al < 40, "弱", "中")), index=common)

    zones = ["高", "中", "低"]
    t_zones = ["强", "中", "弱"]
    acc_rows, mean_rows, cnt_rows = [], [], []

    for fd in forward_days:
        fwd = gc_series.pct_change(fd).shift(-fd).reindex(common)
        acc_r, mean_r, cnt_r = {"窗口": f"{fd} 日"}, {"窗口": f"{fd} 日"}, {"窗口": f"{fd} 日"}
        for sz in zones:
            for tz in t_zones:
                m = (s_z == sz) & (t_z == tz)
                d = fwd[m].dropna()
                key = f"强度{sz}×择时{tz}"
                cnt_r[key] = len(d)
                if len(d) >= 20:
                    acc_r[key] = f"{(d > 0).mean() * 100:.1f}%"
                    mean_r[key] = f"{d.mean() * 100:+.2f}%"
                else:
                    acc_r[key] = f"n={len(d)}"
                    mean_r[key] = "样本不足"
        acc_rows.append(acc_r)
        mean_rows.append(mean_r)
        cnt_rows.append(cnt_r)

    return (pd.DataFrame(acc_rows), pd.DataFrame(mean_rows), pd.DataFrame(cnt_rows))


# ============== 顶部标题 ==============
st.title("🟡 黄金观测面板 v3.12")
_SRC_LABEL_TOP = {"hengsheng": "恒生金融数据库", "akshare": "多源（新浪 / 东财 / ECB）",
                  "cache": "本地缓存", "unknown": "未知"}
st.caption(
    f"数据源：{_SRC_LABEL_TOP.get(status.get('source'), status.get('source'))}（自动）· 9 个核心指标 + 复合指标 · "
    f"数据范围 {df.index.min().date()} ~ {df.index.max().date()}（{data_years:.1f} 年）· "
    f"缓存 {status['age_hours']:.1f} 小时前更新"
)


# ============== 综合信息卡片（两个分数 + 决策建议） ==============
# 先算两边的当前分数（用于顶部综合卡片和 tab1/tab2）
# 滚动分位窗口选择放在 tab1 内部；这里用默认窗口（gold_config.STRENGTH_LOOKBACK_DEFAULT）算 strength
default_lookback = C.STRENGTH_LOOKBACK_DEFAULT
default_result = calc_strength_cached(df, default_lookback)
sent_score_default = default_result["current"]["score"]

timing_result = calc_timing(df)
tcur = timing_result["current"]
tscore = tcur["score"]
tband = tcur["band"]

# 顶部综合信息（两个分数并排 + 一句话决策建议）
top_col1, top_col2, top_col3 = st.columns(3, gap="medium")

with top_col1:
    if sent_score_default is not None:
        sband = default_result["current"]["band"]
        st.html(f"""
        <div class="gauge-box" style="border-color: {sband['color']}; padding: 1rem;">
            <div style="font-size: 0.95rem; color: #666;">基本面强度分（{default_lookback} 年默认）</div>
            <div style="font-size: 3rem; font-weight: bold; line-height: 1; margin: 0.3rem 0; color: {sband['color']};">
                {sent_score_default:.1f}
            </div>
            <div style="font-size: 1rem; color: {sband['color']}; font-weight: 600;">{sband['label']}</div>
        </div>
        """)

with top_col2:
    if tscore is not None:
        st.html(f"""
        <div class="timing-box" style="padding: 1rem;">
            <div style="font-size: 0.95rem; color: #555;">短线择时分</div>
            <div style="font-size: 3rem; font-weight: bold; line-height: 1; margin: 0.3rem 0; color: {tband['color']};">
                {tscore:.1f}
            </div>
            <div style="font-size: 1rem; color: {tband['color']}; font-weight: 600;">{tband['label']}</div>
        </div>
        """)

with top_col3:
    # 综合决策建议（基本面 × 择时）
    def _zone(s, hi=60, lo=40):
        if s is None: return "?"
        if s >= hi: return "high"
        if s <= lo: return "low"
        return "mid"

    def _zone_t(s, hi=60, lo=40):
        if s is None: return "?"
        if s >= hi: return "up"
        if s <= lo: return "down"
        return "side"

    s_z = _zone(sent_score_default)
    t_z = _zone_t(tscore)

    matrix = {
        ("high","up"):   ("🟢 强势共振",   "宏观 + 技术同向走强 · 信号一致",   "#28a745"),
        ("high","side"): ("🟩 强中震荡",   "宏观支持 · 技术待确认",             "#85d98d"),
        ("high","down"): ("🟨 强中回调",   "宏观支持 · 技术转弱（背离）",       "#ffc107"),
        ("mid","up"):    ("🟦 中性偏强",   "技术先行 · 宏观待确认（背离）",     "#90caf9"),
        ("mid","side"):  ("⬜ 双中性",     "宏观与技术均无方向 · 无信号",       "#999999"),
        ("mid","down"):  ("🟧 中性偏弱",   "技术转弱 · 宏观待确认（背离）",     "#ffb74d"),
        ("low","up"):    ("🟧 弱中反弹",   "技术修复 · 宏观未转（背离）",       "#ffb74d"),
        ("low","side"):  ("🟥 弱中震荡",   "宏观压制 · 技术待确认",             "#e57373"),
        ("low","down"):  ("🔴 弱势共振",   "宏观 + 技术同向走弱 · 信号一致",   "#dc3545"),
    }
    title, advice, color = matrix.get((s_z, t_z), ("❓ 数据缺失", "等待数据", "#999"))
    st.html(f"""
    <div style="background: {color}15; border: 3px solid {color};
                border-radius: 0.8rem; padding: 1rem; text-align: center; height: 100%;">
        <div style="font-size: 0.95rem; color: #666;">综合决策建议（基本面 × 技术面）</div>
        <div style="font-size: 1.3rem; font-weight: bold; color: {color}; margin: 0.3rem 0;">
            {title}
        </div>
        <div style="font-size: 0.95rem; color: #333;">
            {advice}
        </div>
    </div>
    """)


st.markdown("---")


# ============== 三个 tab ==============
tab1, tab2, tab3 = st.tabs(["📊 基本面强度指数", "⚡ 短线择时指数", "🎯 交易信号"])


# ============== Tab 1：基本面强度指数 ==============
with tab1:
    st.markdown("### ⏱ 滚动分位窗口（基本面只看长期分位）")

    options = [str(y) if isinstance(y, int) else y for y in C.STRENGTH_LOOKBACK_OPTIONS]
    default_idx = C.STRENGTH_LOOKBACK_OPTIONS.index(C.STRENGTH_LOOKBACK_DEFAULT)
    choice = st.radio(
        "选择滚动分位窗口",
        options,
        index=default_idx,
        horizontal=True,
        label_visibility="collapsed",
        key="strength_lookback_radio",
    )
    lookback_years = C.STRENGTH_LOOKBACK_OPTIONS[options.index(choice)]
    lookback_label = f"{lookback_years} 年" if isinstance(lookback_years, int) else lookback_years
    st.caption(
        f"💡 短窗口（3 年）反应灵敏但波动大；长窗口（10 年/全样本）更稳定但反应滞后。"
        f"当前数据 {data_years:.1f} 年，选 {lookback_label}。"
    )

    # 按选择的窗口计算
    result = calc_strength_cached(df, lookback_years)
    # 档位胜率表提前算好，供「决策逻辑」文案与下方 expander 共用（避免写死数字）
    perf_df = _band_performance_table(result["index"], df["GC"])
    cur = result["current"]
    score = cur["score"]
    band = cur["band"]
    weights = result["weights"]

    # 窗口对比小卡片
    st.markdown("---")
    st.markdown("### 📊 各窗口强度分对比")

    with st.spinner("🔄 计算各窗口强度分..."):
        compare_results = {y: calc_strength(df, lookback_years=y) for y in C.STRENGTH_LOOKBACK_OPTIONS}

    compare_cols = st.columns(len(C.STRENGTH_LOOKBACK_OPTIONS), gap="small")
    for col, y in zip(compare_cols, C.STRENGTH_LOOKBACK_OPTIONS):
        with col:
            r = compare_results[y]
            s = r["current"]["score"]
            b = r["current"]["band"]
            is_current = (y == lookback_years)
            label = f"{y}{' ✓' if is_current else ''}"
            st.metric(
                label=label,
                value=f"{s:.1f}",
                delta=b["label"],
                delta_color="off",
            )

    # 基本面历史走势（紧挨窗口对比）
    st.markdown("---")
    # 时间维度选择：与回测板块的净值曲线窗口同一套口径（全样本 / 近 20 年 / … / 近 1 年）
    _hist_win = st.radio("强度指数历史窗口", list(_WIN_YEARS), index=0, horizontal=True,
                         key="strength_hist_win", label_visibility="collapsed")
    st.markdown(f"### 📈 强度指数历史走势（{lookback_label}窗口 · {_hist_win}）")

    hist_full = result["index"].dropna()
    if len(hist_full) > 0:
        fv = hist_full.first_valid_index()
        hist = hist_full[hist_full.index >= fv]
    else:
        hist = hist_full

    # 按选中的时间维度切片（基准 = 指数序列的最后一个有效日，不是「今天」）
    _n = _WIN_YEARS.get(_hist_win)
    if _n is not None and len(hist) > 0:
        _cut = hist.index[-1] - pd.DateOffset(years=_n)
        _hist = hist[hist.index >= _cut]
        if len(_hist) < 2:            # 区间内有效样本不足 → 退回全区间并说明
            _hist = hist
            st.caption(f"⚠️ 近 {_n} 年内有效样本不足（滚动分位窗口 = {lookback_label}），已显示全部可用区间。")
    else:
        _hist = hist

    fig = go.Figure()
    for low, high, label, _, _, color in [
        (0, 20, "极弱", "", "", "#dc3545"),
        (20, 40, "偏弱", "", "", "#e57373"),
        (40, 60, "中性", "", "", "#ffc107"),
        (60, 80, "偏强", "", "", "#85d98d"),
        (80, 100, "极偏强", "", "", "#28a745"),
    ]:
        if len(_hist) > 0:
            fig.add_vrect(
                x0=_hist.index[0], x1=_hist.index[-1],
                fillcolor=color, opacity=0.15, line_width=0,
                layer="below",
            )

    fig.add_trace(go.Scatter(
        x=_hist.index, y=_hist,
        mode="lines",
        line=dict(color="#daa520", width=2),
        name=f"{lookback_label}窗口",
        fill="tozeroy",
        fillcolor="rgba(218,165,32,0.15)",
    ))
    fig.add_hline(y=20, line_dash="dot", line_color="red", opacity=0.5, annotation_text="20（极弱）")
    fig.add_hline(y=80, line_dash="dot", line_color="green", opacity=0.5, annotation_text="80（极偏强）")
    fig.add_hline(y=50, line_dash="dot", line_color="gray", opacity=0.3)

    fig.update_layout(
        height=400,
        xaxis_title="日期",
        yaxis=dict(title="强度指数", range=[0, 100]),
        hovermode="x unified",
    )
    st.plotly_chart(fig, use_container_width=True,
                    key=f"strength-history-{lookback_years}-{list(_WIN_YEARS).index(_hist_win)}")
    if len(_hist) > 0:
        st.caption(f"💡 区间：{_hist.index[0].date()} ~ {_hist.index[-1].date()}"
                   f"（{len(_hist)} 个有效交易日）· 时间维度基准为指数序列最后有效日")

    # 顶部大圆盘
    st.markdown("---")
    if score is not None:
        gauge_color = band["color"]
        st.html(f"""
        <div class="gauge-box" style="border-color: {gauge_color};">
            <div style="font-size: 1.1rem; color: #666;">市场强度指数 · 0-100</div>
            <div class="gauge-score" style="color: {gauge_color};">{score:.1f}</div>
            <div style="font-size: 1.4rem; font-weight: 600; color: #333; margin: 0.5rem 0;">
                {band['label']}（{band['range']}）
            </div>
            <div style="font-size: 1.1rem; color: #333;">
                {band['action']}
            </div>
            <div style="font-size: 0.85rem; color: #888; margin-top: 0.5rem;">
                基于 7 个驱动指标加权 · 三大维度各 1/3 · {lookback_years} 年滚动分位
            </div>
            <div style="font-size: 0.78rem; color: #aaa; margin-top: 0.3rem;">
                计分：50（中性基准） + Σ(热分 − 50) × 权重　·　正向加分 / 负向减分
            </div>
            <div style="font-size: 0.78rem; color: #b08a00; margin-top: 0.3rem;">
                ⚠️ 档位只描述状态，不给买卖指令 —— 实测各档位后续呈动量逻辑，见下方「各档位历史表现」
            </div>
        </div>
        """)

    # 指标说明
    with st.expander("📖 指标说明 · 打分原则与决策逻辑", expanded=False):
        # 档位胜率随窗口变化，这里按当前窗口动态生成表格与结论
        _sum = _band_summary(perf_df)
        _rows_all = _sum.get("rows", [])
        _band_rows = []
        for _x in _rows_all:
            _thin = _x["n"] < _sum.get("min_samples", 20)
            _c20 = f"{_x['w20']:.1f}%" if _x["w20"] is not None else "-"
            _c60 = f"{_x['w60']:.1f}%" if _x["w60"] is not None else "-"
            if _thin:
                _c60 += f"（样本 {_x['n']} 天，不足以判定）"
            elif _x["name"] == _sum.get("min_name"):
                _c60 += "（最低）"
            elif _x["name"] == _sum.get("max_name"):
                _c60 += "（最高）"
            _band_rows.append(f"| {_x['name']} | {_x['n']} | {_c20} | {_c60} |")
        _band_table = "\n".join(_band_rows) if _band_rows else "| - | - | - |"
        _min_name = _sum.get("min_name", "-")
        _min60 = _sum.get("min60", "-")
        _max_name = _sum.get("max_name", "-")
        _max60 = _sum.get("max60", "-")
        _weak_share = _sum.get("weak_share", "-")
        try:
            _below_random = "比掷硬币还差" if float(_min60.rstrip("%")) < 50 else "接近随机水平"
        except Exception:
            _below_random = "接近随机水平"
        st.markdown("""
### 一、打分原则（7 个指标 → 0-100 强度分）

每个指标用 **{lookback_years} 年滚动分位**标准化到 0-100，再按"对黄金的方向"映射成"利多热分"，
最后加权平均得到市场强度指数。

| 指标 | 方向 | 经济含义 |
|---|---|---|
| 🟢 10Y-2Y 利差 | 正向 | 利差大=经济预期乐观=黄金强势 |
| 🟢 30Y-10Y 期限溢价 | 正向 | 期限溢价高=长期通胀担忧=黄金强势 |
| 🟢 金/股比 | 正向 | 黄金相对股票越贵=避险强度强 |
| 🟢 金/油比 | 正向 | 黄金相对能源越贵=避险强度强 |
| 🟢 金/铜比 | 正向 | 黄金相对工业品越贵=避险强度强 |
| 🔴 10Y 美债 | 负向 | 实际利率越高=持有黄金机会成本越高=黄金弱 |
| 🔴 美元指数 DXY | 负向 | 美元越强=以美元计价的黄金越贵=黄金弱 |

**权重**：三大维度（利率定价线 A / 美元定价线 B / 相对定价线 G）各占 **1/3**，类内平分到每个指标。

### 二、计分公式 · 正向指标加分，负向指标减分

```
强度分 = 50（中性基准） + Σ(热分 − 50) × 权重
```

- **正向指标**（🟢）：热分 > 50 → **净推动为正 → 加分**（推高强度）
- **负向指标**（🔴）：热分 < 50 → **净推动为正 → 加分**；热分 > 50 → **净推动为负 → 减分**（拖累强度）

⚠️ 关键澄清：**负向指标不是"加分项"，它最终会拉低强度分。**
"负向"只描述指标自身的涨跌方向对黄金的影响，计分时一律是「减去它偏离中性的部分」。

| 指标 | 自身分位高时 | 对强度分的净推动 |
|---|---|---|
| 🟢 正向（如金/股比） | 高位 = 对黄金有利 | **加分**（+） |
| 🔴 负向（如 DXY） | 高位 = 对黄金不利 | **减分**（−） |

### 三、DXY 涨跌如何影响强度分？（负向指标实例）

DXY 的"热分" = **100 − DXY 原始分位**，所以：

| DXY 走势 | 原始分位 | 热分 | 净推动 | 结果 |
|---|---|---|---|---|
| 上涨 📈 | 高（80） | 20 | **−10.00**（拖累） | 强度分被拉低 |
| 不变 ➡️ | 中（50） | 50 | 0（中性） | 不影响 |
| 下跌 📉 | 低（20） | 80 | **+10.00**（推高） | 强度分被拉高 |

**简记**：美元走强 → 黄金强度变冷（减分）；美元走弱 → 黄金强度变热（加分）。

### 四、决策逻辑 · 档位是状态描述，不是买卖指令

设计上原本是**逆向逻辑**（强度高=过热=该卖），但实测数据不支持：

| 档位 | 样本（天） | 20 日上涨概率 | 60 日上涨概率 |
|---|---|---|---|
{band_table}

**三条结论**（当前「{lookback_years}」窗口实测）：
1. 按"强度低买高卖"操作**没有稳定正期望** —— 当前窗口下 {_min_name} 之后 60 日胜率 {_min60}，{_below_random}
2. 这个指数实际是**趋势强度 / 动量温度计**，不是估值尺
3. ⚠️ **低分 ≠ 黄金便宜** —— 历史上有 {_weak_share} 的时间落在偏弱区，主因是 10Y 美债利率长期高企、持续压制 A 维度

**正确用法**：
- 把分数当"市场强度温度"参考，不当买卖触发器
- 关注**变化方向**（从低位快速回升 / 从高位快速回落），比绝对水平信息量更大
- 与「短线择时指数」交叉验证，两个指数方向背离时最需要谨慎
- 具体各档位胜率见下方「📊 各档位历史表现」
""".replace("{lookback_years}", lookback_label)
   .replace("{band_table}", _band_table)
   .replace("{_min_name}", _min_name)
   .replace("{_min60}", _min60)
   .replace("{_max_name}", _max_name)
   .replace("{_max60}", _max60)
   .replace("{_weak_share}", _weak_share)
   .replace("{_below_random}", _below_random))

    # 三大维度强度卡片
    st.markdown("---")
    st.markdown("### 🎯 三大维度强度")

    cur_dims = cur.get("dimensions", {})
    directions = cur.get("directions", {})
    net_contributions = cur.get("net_contributions", {})

    dim_codes_ordered = ["A", "B", "G"]
    dim_cols = st.columns(3, gap="small")

    for col, dim_code in zip(dim_cols, dim_codes_ordered):
        with col:
            d = cur_dims.get(dim_code)
            if not d:
                continue
            dim_color = d["color"]
            dim_band = d["band"]
            dim_band_color = dim_band["color"]
            dim_score = d["score"] if d["score"] is not None else 0

            st.html(f"""
            <div class="dim-card" style="background: {dim_color}15; border: 2px solid {dim_color};">
                <div class="dim-name" style="color: {dim_color};">{dim_code} · {d['name']}</div>
                <div class="dim-weight">权重 {d['weight']*100:.1f}%</div>
                <div class="dim-card-score" style="color: {dim_band_color};">{dim_score:.1f}</div>
                <div class="dim-band" style="color: {dim_band_color};">{dim_band['label']}</div>
                <div class="dim-action">{dim_band['action']}</div>
            </div>
            """)

            for name, comp in d["components"].items():
                direction = directions.get(name, "positive")
                dir_icon = "🟢" if direction == "positive" else "🔴"
                row_class = "ind-row-positive" if direction == "positive" else "ind-row-negative"
                ind_weight = weights[name] if name in weights else 0
                # 净推动（正=推高强度，负=拖累强度）
                net = net_contributions.get(name)
                if net is None:
                    net_txt, net_color = "—", "#999"
                elif net > 0.01:
                    net_txt, net_color = f"↑ +{net:.2f}", "#28a745"
                elif net < -0.01:
                    net_txt, net_color = f"↓ {net:.2f}", "#dc3545"
                else:
                    net_txt, net_color = "— 0.00", "#999"
                st.html(f"""
                <div class="ind-row {row_class}">
                    <span class="ind-dir">{dir_icon}</span>
                    <span class="ind-name">{name}</span>
                    <span class="ind-pct">{comp:.0f}</span>
                    <span class="ind-weight">{ind_weight*100:.0f}%</span>
                    <span style="min-width:78px; text-align:right; font-weight:600; color:{net_color};">
                        {net_txt}
                    </span>
                </div>
                """)
            st.caption("右侧 = 净推动（正=推高强度 / 负=拖累强度）")

    # ============ 7 个核心指标历史走势（按维度分组子图） ============
    st.markdown("---")
    st.markdown("### 📉 7 个核心指标历史走势（按维度分组）")

    c1, c2 = st.columns([1, 2], gap="medium")
    with c1:
        chart_mode = st.radio(
            "显示模式",
            ["原始价格 / 比率", "强度分位（0-100）"],
            horizontal=True,
            label_visibility="collapsed",
            key="indicator_chart_mode",
        )
    with c2:
        ind_period = st.selectbox(
            "时间区间",
            ["1 年", "3 年", "5 年", "全部"],
            index=1,
            key="indicator_chart_period",
            label_visibility="collapsed",
        )

    st.caption(
        "💡 **原始价格 / 比率**：各指标独立 y 轴，看价格本身怎么走。"
        "**强度分位（0-100）**：统一量纲，已按方向语义反转（分位越高 = 对黄金越有利），"
        "可以直接横向对比谁在推动强度。"
    )

    # 复合指标列（利差 / 期限溢价 / 金股比 / 金油比 / 金铜比）
    df_ext = add_composite_columns(df)

    # 维度分组：代码 → [(指标中文名, 原始列名, 颜色)]
    IND_GROUPS = [
        ("A", "利率定价线", [
            ("10Y-2Y 利差", "spread_10y_2y", "#4169e1"),
            ("10Y 美债", "US10Y", "#5b8ff9"),
            ("30Y-10Y 期限溢价", "term_premium_30y10y", "#78a9f3"),
        ]),
        ("B", "美元定价线", [
            ("美元指数", "DXY", "#28a745"),
        ]),
        ("G", "相对定价线", [
            ("金/股比", "gold_sp500", "#daa520"),
            ("金/油比", "gold_oil", "#e0b03c"),
            ("金/铜比", "gold_copper", "#ecc766"),
        ]),
    ]

    # 时间区间过滤
    days_map = {"1 年": 365, "3 年": 1095, "5 年": 1825, "全部": None}
    days = days_map[ind_period]
    if days is not None and len(df_ext) > 0:
        cutoff_ind = df_ext.index.max() - timedelta(days=days)
        df_plot = df_ext[df_ext.index >= cutoff_ind]
    else:
        df_plot = df_ext

    # subplot 布局：A 维度 3 列 / B 维度跨 3 列 / G 维度 3 列
    specs = [
        [{}, {}, {}],
        [{"colspan": 3}, None, None],
        [{}, {}, {}],
    ]
    subplot_titles = [
        "A · 10Y-2Y 利差 (%)",
        "A · 10Y 美债 (%)",
        "A · 30Y-10Y 期限溢价 (%)",
        "B · 美元指数 DXY",
        "G · 金/股比",
        "G · 金/油比",
        "G · 金/铜比",
    ]
    # (row, col) 位置，与 subplot_titles 顺序对应
    positions = [(1, 1), (1, 2), (1, 3), (2, 1), (3, 1), (3, 2), (3, 3)]

    fig_ind = make_subplots(
        rows=3, cols=3,
        specs=specs,
        shared_xaxes=True,
        vertical_spacing=0.075,
        horizontal_spacing=0.045,
        subplot_titles=subplot_titles,
    )

    title_idx = 0
    for dim_code, dim_name, items in IND_GROUPS:
        for ind_name, raw_col, color in items:
            row, col = positions[title_idx]
            title_idx += 1

            if chart_mode == "原始价格 / 比率":
                if raw_col not in df_plot.columns:
                    continue
                series = df_plot[raw_col]
                unit = "%" if raw_col in ("US10Y", "US2Y", "US30Y", "spread_10y_2y",
                                          "term_premium_30y10y", "TIPS10Y") else ""
                y_label = f"{ind_name}（{unit}）" if unit else ind_name
            else:
                if ind_name not in result["components"]:
                    continue
                series = result["components"][ind_name]
                series = series[series.index >= df_plot.index.min()] if len(df_plot) > 0 else series
                y_label = f"{ind_name} 分位"

            series = series.dropna()
            if len(series) == 0:
                continue

            # 当前值（最后有效点）
            cur_val = series.iloc[-1]
            fig_ind.add_trace(
                go.Scatter(
                    x=series.index, y=series,
                    mode="lines",
                    name=ind_name,
                    line=dict(color=color, width=1.8),
                    hovertemplate=f"{ind_name}: %{{y:.2f}}<extra></extra>",
                ),
                row=row, col=col,
            )
            # 当前值水平虚线
            fig_ind.add_hline(
                y=float(cur_val), line_dash="dot", line_color=color, opacity=0.45,
                row=row, col=col,
            )
            fig_ind.update_yaxes(title_text=y_label, row=row, col=col, title_font_size=10)

    # 分位模式下加 20/50/80 参考带
    if chart_mode == "强度分位（0-100）":
        for r, c in positions:
            fig_ind.add_hline(y=50, line_dash="dot", line_color="#999", opacity=0.35, row=r, col=c)
            fig_ind.add_hline(y=80, line_dash="dot", line_color="#28a745", opacity=0.25, row=r, col=c)
            fig_ind.add_hline(y=20, line_dash="dot", line_color="#dc3545", opacity=0.25, row=r, col=c)
            fig_ind.update_yaxes(range=[0, 100], row=r, col=c)

    fig_ind.update_layout(
        height=760,
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        margin=dict(t=90, b=40, l=55, r=20),
    )
    # subplot 标题样式
    for ann in fig_ind.layout.annotations:
        ann.font.size = 12
        ann.font.color = "#333"

    st.plotly_chart(
        fig_ind, use_container_width=True,
        key=f"indicator-history-{chart_mode}-{ind_period}",
    )
    st.caption(
        "📌 虚线 = 各指标当前值位置。"
        + ("（分位模式：绿线=80 强、红线=20 弱、灰线=50 中性）" if chart_mode == "强度分位（0-100）" else "")
    )

    # 指标贡献明细
    st.markdown("---")
    st.markdown("### 📊 指标贡献明细（按贡献排序）")


    if cur["components"]:
        rows = []
        for name, comp in cur["components"].items():
            weight = result["weights"].get(name, 0)
            direction = directions.get(name, "positive")
            net = net_contributions.get(name)
            # 原始分位（指标本身在历史上的百分位；负向指标 = 100 − 热分）
            raw_pct = (100 - comp) if direction == "negative" else comp
            if net is None:
                effect = "—"
            elif net > 0.01:
                effect = "↑ 推高"
            elif net < -0.01:
                effect = "↓ 拖累"
            else:
                effect = "— 中性"
            rows.append((name, raw_pct, comp, weight, net, effect, direction))
        # 按净推动降序：最推高的在最前，最拖累的在最后
        rows.sort(key=lambda r: (r[4] is None, -(r[4] or 0)))

        contrib_data = pd.DataFrame(
            rows, columns=["指标", "原始分位", "热分（方向调整后）", "权重", "净推动", "影响", "方向"]
        )
        contrib_data["原始分位"] = contrib_data["原始分位"].map(lambda x: f"{x:.1f}")
        contrib_data["热分（方向调整后）"] = contrib_data["热分（方向调整后）"].map(lambda x: f"{x:.1f}")
        contrib_data["权重"] = contrib_data["权重"].map(lambda x: f"{x*100:.1f}%")
        contrib_data["净推动"] = contrib_data["净推动"].map(
            lambda x: "—" if x is None or pd.isna(x) else f"{x:+.2f}"
        )
        contrib_data["方向"] = contrib_data["方向"].map(lambda x: "🟢 正向" if x == "positive" else "🔴 负向")

        st.dataframe(
            contrib_data[["指标", "方向", "原始分位", "热分（方向调整后）", "权重", "净推动", "影响"]],
            use_container_width=True, hide_index=True,
        )
        st.caption(
            "🧮 **计分公式**：强度分 = 50（中性基准） + Σ(热分 − 50) × 权重。"
            "正向指标热分↑ → 净推动为正（推高强度）；负向指标热分↓ → 净推动为负（拖累强度）。"
            "原始分位 = 指标本身的历史百分位；热分 = 按方向语义调整后的值。"
        )

    # 各档位历史表现（实测胜率）
    _s_valid = result["index"].dropna()
    _s_from = _s_valid.index.min().date() if len(_s_valid) else None
    with st.expander(
        f"📊 各档位历史表现（实测数据 · {_s_from} 至今）" if _s_from else "📊 各档位历史表现（实测数据）",
        expanded=False,
    ):
        if perf_df is not None:
            st.dataframe(perf_df, use_container_width=True, hide_index=True)
            _sum2 = _band_summary(perf_df)
            st.caption(
                "⚠️ **实测结论**：各档位后续表现呈**动量逻辑**而非逆向逻辑 —— "
                f"当前「{lookback_label}」窗口下，**{_sum2.get('min_name', '-')}** 档 60 日上涨概率最低"
                f"（{_sum2.get('min60', '-')}），**{_sum2.get('max_name', '-')}** 档最高"
                f"（{_sum2.get('max60', '-')}）。"
                "因此档位只描述市场状态，**不承载买卖指令**。"
                "⚠️ 换滚动分位窗口结论会变，别把某一个窗口的结果当成定论。"
            )
            st.markdown("""
**怎么用这张表**：
- **绝对水平**：告诉你"现在市场处在什么状态"（弱势区 / 震荡区 / 强势区）
- **20 日胜率**：反映短期动量延续概率（高分位 → 后续偏涨）
- **60 日胜率**：反映中期表现
- **信号转向**：比绝对水平更有价值 —— 分数从低位快速回升 / 从高位快速回落，比"当前是 30 还是 70"信息量更大
""")
        else:
            st.info("样本不足，暂无法统计")


# ============== Tab 2：短线择时指数 ==============
with tab2:
    # 技术面大圆盘 + 5 指标贡献
    st.markdown("### ⚡ 短线择时指数 · 5 个技术指标")

    tcol1, tcol2 = st.columns([1, 2], gap="medium")
    with tcol1:
        st.html(f"""
        <div class="timing-box">
            <div style="font-size: 1rem; color: #555;">短线择时分 · 0-100</div>
            <div class="timing-score" style="color: {tband['color']};">{tscore:.1f}</div>
            <div style="font-size: 1.2rem; font-weight: 600; color: {tband['color']};">
                {tband['label']}
            </div>
            <div style="font-size: 0.95rem; color: #555; margin-top: 0.3rem;">
                {tband['action']}
            </div>
        </div>
        """)

    with tcol2:
        st.markdown("**5 个技术指标（各占 20%）**")
        for name, comp in tcur["components"].items():
            bar_pct = comp / 100 if comp else 0
            bar_color = "#28a745" if comp >= 60 else ("#dc3545" if comp <= 40 else "#ffc107")
            st.html(f"""
            <div style="display: flex; align-items: center; padding: 0.4rem 0; gap: 0.8rem;">
                <div style="min-width: 150px; font-size: 0.9rem;">{name}</div>
                <div style="flex-grow: 1; height: 18px; background: #f0f0f0; border-radius: 9px; position: relative;">
                    <div style="position: absolute; top: 0; left: 0; height: 100%;
                                width: {bar_pct*100:.1f}%; background: {bar_color};
                                border-radius: 9px;"></div>
                    <div style="position: absolute; top: 0; left: 50%; height: 100%;
                                border-left: 1px dashed #999;"></div>
                </div>
                <div style="min-width: 60px; text-align: right; font-weight: 600; color: {bar_color};">
                    {comp:.1f}
                </div>
            </div>
            """)
        st.caption(
            "💡 **5 个指标**：趋势（z-score 价格偏离 MA60）/ 动量（20 日 ROI）/ RSI 14 / "
            "动态最大回撤（60 日窗口）/ 连续涨/跌天数（streak）。"
            "≥60=强势 / 40-60=震荡 / ≤40=弱势。"
        )

    # 决策矩阵
    st.markdown("---")
    st.markdown("### 🎲 综合决策矩阵 · 基本面 × 技术面")

    matrix_cols = st.columns([1, 2], gap="medium")
    with matrix_cols[0]:
        s_z = _zone(sent_score_default)
        t_z = _zone_t(tscore)
        title, advice, color = matrix.get((s_z, t_z), ("❓ 数据缺失", "等待数据", "#999"))
        st.html(f"""
        <div style="background: {color}15; border: 3px solid {color};
                    border-radius: 0.8rem; padding: 1.5rem; text-align: center;">
            <div style="font-size: 0.9rem; color: #666;">当前决策建议</div>
            <div style="font-size: 1.4rem; font-weight: bold; color: {color}; margin: 0.5rem 0;">
                {title}
            </div>
            <div style="font-size: 0.95rem; color: #333; margin-top: 0.5rem;">
                {advice}
            </div>
            <div style="font-size: 0.8rem; color: #888; margin-top: 0.8rem;">
                基本面 {sent_score_default:.1f}（{s_z}）× 技术面 {tscore:.1f}（{t_z}）
            </div>
        </div>
        """)

    with matrix_cols[1]:
        st.markdown("""
        | | **择时强** | **择时中** | **择时弱** |
        |---|---|---|---|
        | **强度高** | 🟢 强势共振 | 🟩 强中震荡 | 🟨 强中回调 |
        | **强度中** | 🟦 中性偏强 | ⬜ 双中性 | 🟧 中性回调 |
        | **强度低** | 🟧 弱中修复 | 🟥 弱中震荡 | 🔴 弱势共振 |
        """)
        st.caption(
            "💡 **共振**（两指数同向）= 信号一致，参考价值高；**背离** = 两边打架，最需要谨慎。"
            "各格的历史胜率见下方「双指数组合胜率」。"
        )

    # 组合胜率实测表（跟随 tab1 选中的滚动分位窗口，与面板上看到的强度指数保持一致）
    with st.expander("📊 双指数组合胜率（实测 · 3×3 矩阵）", expanded=False):
        acc_df, mean_df, cnt_df = _combo_matrix_table(
            result["index"], timing_result["index"], df["GC"]
        )
        if acc_df is not None:
            st.markdown(f"**各组合后续上涨概率**（强度指数取「{lookback_label}」窗口）")
            st.dataframe(acc_df, use_container_width=True, hide_index=True)
            st.markdown("**各组合后续平均涨跌幅**")
            st.dataframe(mean_df, use_container_width=True, hide_index=True)
            st.markdown("**样本量**（样本 < 20 显示为 n=xx，需谨慎解读）")
            st.dataframe(cnt_df, use_container_width=True, hide_index=True)
            # 动态找出样本最少的格子，替掉写死的数字
            _thin = []
            for _fd_row in cnt_df.index:
                _win = cnt_df.loc[_fd_row]
                for _k, _v in _win.items():
                    if _k == "窗口":
                        continue
                    if isinstance(_v, (int, np.integer)) and _v < 100:
                        _thin.append((f"{_fd_row} · {_k}", int(_v)))
            _thin.sort(key=lambda x: x[1])
            if _thin:
                _worst = "、".join(f"「{_n}」仅 {_v} 天" for _n, _v in _thin[:2])
                st.caption(f"⚠️ 部分格子样本不足（{_worst}），高胜率可能来自特定行情阶段，不宜外推。")
            st.caption(
                "💡 样本只统计两个指数同时有值的区间：滚动分位窗口越长，"
                "早期历史越短（如 5 年窗口 = 前 5 年无分位样本），格子样本就越少。"
            )
        else:
            st.info("样本不足，暂无法统计")

    # 短线择时各档位胜率
    with st.expander("📊 短线择时各档位历史表现（实测）", expanded=False):
        from timing import TIMING_BANDS
        t_perf = _band_performance_table(timing_result["index"], df["GC"], bands=TIMING_BANDS)
        if t_perf is not None:
            st.dataframe(t_perf, use_container_width=True, hide_index=True)
            st.caption(
                "💡 **择时指数呈 U 型（两端强、中间弱）**：偏弱区（≤40）之后 20 日上涨概率最高（超卖反弹），"
                "震荡区（40-60）最低（无方向信号）。这与强度指数的动量逻辑互补——"
                "**一个偏动量，一个偏均值回归**。"
            )
        else:
            st.info("样本不足，暂无法统计")

    # 综合运用说明
    with st.expander("🧭 两个指数怎么综合用", expanded=False):
        # 胜率随滚动分位窗口变化，这里按当前窗口动态取值，避免写死结论
        def _wr(key, fd=20):
            """从当前窗口的 3×3 胜率表里取值，取不到就返回 '-'"""
            try:
                row = acc_df[acc_df["窗口"] == f"{fd} 日"]
                if len(row) == 0:
                    return "-"
                return str(row.iloc[0][key])
            except Exception:
                return "-"

        _hi_hi = _wr("强度高×择时强")
        _lo_lo = _wr("强度低×择时弱", 60)
        _mid_weak = _wr("强度中×择时弱")
        _mid_mid = _wr("强度中×择时中")
        _lo_hi = _wr("强度低×择时强")
        _hi_weak = _wr("强度高×择时弱")

        st.markdown(f"""
### 一、两个指数的分工

| | 强度指数（基本面） | 短线择时指数 |
|---|---|---|
| 时间尺度 | 滚动分位（3/5/10 年/全样本，慢变量） | 20-60 日技术信号（快变量） |
| 组成 | 利率 / 美元 / 相对定价 3 维度 | 趋势 / 动量 / RSI / 回撤 / 连续涨跌 5 指标 |
| 实测特征 | 动量逻辑（高分→后续偏涨） | U 型（两端强、中间弱，超卖反弹明显） |

**同期相关性仅 +0.20**（低相关 → 天然互补）。

**领先性**：择时领先强度时相关性衰减很慢（lag 20 日仍 +0.19），而强度领先择时时衰减很快（lag 20 日掉到 +0.07）。
→ 说明**择时指数更新更快，强度指数更"慢"**，两个天然互补。

### 二、组合信号怎么读（实测胜率 · 当前「{lookback_label}」窗口）

| 组合 | 含义 | 参考价值 |
|---|---|---|
| **强度高 + 择时强** | 宏观有利 + 技术强势（同向共振） | 20 日胜率 {_hi_hi} |
| **强度低 + 择时弱** | 宏观压制 + 技术弱势（同向共振） | 60 日胜率 {_lo_lo} |
| **强度中 + 择时弱** | 宏观中性 + 技术超跌 | 20 日胜率 {_mid_weak}（样本少） |
| **强度低 + 择时强** | 宏观压制 + 技术修复（背离） | 20 日胜率 {_lo_hi}，弱反弹 |
| **强度高 + 择时弱** | 宏观有利 + 技术回调（背离） | 20 日胜率 {_hi_weak}，等技术修复 |
| **强度中 + 择时中** | 双中性 | 20 日胜率 {_mid_mid}，无方向信号 |

### 三、实操流程建议

1. **先看强度指数**定大方向（宏观 + 相对定价的中期背景）
2. **再看短线择时**定入场时点和节奏
3. **两者共振时信号最一致**，背离时两边打架，最需要谨慎
4. **背离时以强度指数为主**——择时更多是时点问题
5. **关注变化方向而非绝对水平**（从低位回升 / 从高位回落）

### 四、⚠️ 重要提醒

- 胜率只统计两个指数**同时有值**的区间（滚动分位窗口越长，可用历史越短），**未考虑交易成本、参数过拟合、样本外验证**
- **胜率对窗口敏感**：不同滚动分位窗口下结论可能相反（例如"强度高+择时强"在 5 年窗口下 60 日胜率 61%，在全样本窗口下只有 34%）——**别把某一个窗口的结果当成定论**
- 部分组合格子样本 < 50 天，高胜率可能来自特定行情阶段
- 两个指数都是**描述现状**，不是预测未来——请配合持仓规模、宏观事件等独立信息
""")

    # 5 指标说明
    with st.expander("📖 5 个技术指标 · 编制方法", expanded=False):
        st.markdown("""
### 5 个指标编制（各占 1/5 = 20%）

| 指标 | 编制方法 | 解读 |
|---|---|---|
| **趋势（z-score）** | (价格 − MA60) / std60，映射到 [0, 100] | 价格偏离 60 日均线几个 sigma。>0=在均线之上，<0=在均线之下 |
| **动量（20 日 ROI）** | 20 日涨跌幅，映射到 [0, 100] | 短期涨幅。>+5%=强势，<-5%=弱势 |
| **RSI 14** | 经典 14 日 RSI（0-100） | 超买超卖。>70=超买，<30=超卖 |
| **动态最大回撤（60 日）** | (价格 − 60 日最高价) / 60 日最高价，映射到 [0, 100] | 当前距近期高点的回撤。0=创新高，-30%=深度回撤 |
| **连续涨/跌天数** | streak（连续同号日数），[-10, +10] 映射到 [0, 100] | 短期趋势的连续性。+5=连涨 5 天（强动量），-5=连跌 5 天（弱动量）|

**方向语义**：5 个指标均**正向**——数值越大越强，越小越弱。
- 综合分 ≥60 → 偏强档 → 短期动量延续占优
- 综合分 ≤40 → 偏弱档 → 短期趋势延续风险高
- 40-60 → 震荡档 → 无方向性信号

⚠️ **两个指数方向语义相同**（都是"数值越大越强"），但实测行为不同：
强度指数是**动量逻辑**（高档位后续胜率更高），择时指数是 **U 型**（两端强、中间弱，超卖反弹明显）。
所以不能简单说"一个该买一个该卖"——两边都只描述现状，方向判断留给使用者。
两个指数做 3×3 矩阵综合判断，可避开单一信号陷阱。
""")

    # 择时历史走势图（含时间区间选择）
    st.markdown("---")
    st.markdown("### 📈 短线择时历史走势")

    period_choice = st.selectbox(
        "时间区间",
        ["1 个月", "3 个月", "6 个月", "1 年", "2 年", "全部"],
        index=2,
        key="timing_period",
        label_visibility="collapsed",
    )
    period_days_map = {
        "1 个月": 30, "3 个月": 90, "6 个月": 180, "1 年": 365, "2 年": 730, "全部": None
    }
    days = period_days_map[period_choice]

    hist_full_t = timing_result["index"].dropna()
    if days is not None and len(hist_full_t) > 0:
        cutoff_t = hist_full_t.index.max() - timedelta(days=days)
        hist_t = hist_full_t[hist_full_t.index >= cutoff_t]
    else:
        hist_t = hist_full_t

    if len(hist_t) == 0:
        st.warning("选定时间区间内无数据")
    else:
        fig = go.Figure()
        # 5 档背景色带
        for low, high, label, _, _, color in [
            (0, 20, "极弱", "", "", "#dc3545"),
            (20, 40, "偏弱", "", "", "#e57373"),
            (40, 60, "震荡", "", "", "#ffc107"),
            (60, 80, "偏强", "", "", "#85d98d"),
            (80, 100, "极强", "", "", "#28a745"),
        ]:
            fig.add_vrect(
                x0=hist_t.index[0], x1=hist_t.index[-1],
                fillcolor=color, opacity=0.15, line_width=0,
                layer="below",
            )

        fig.add_trace(go.Scatter(
            x=hist_t.index, y=hist_t,
            mode="lines",
            line=dict(color="#1976d2", width=2),
            name="短线择时分",
            fill="tozeroy",
            fillcolor="rgba(25,118,210,0.15)",
        ))
        fig.add_hline(y=20, line_dash="dot", line_color="red", opacity=0.5, annotation_text="20（极弱）")
        fig.add_hline(y=80, line_dash="dot", line_color="green", opacity=0.5, annotation_text="80（极强）")
        fig.add_hline(y=50, line_dash="dot", line_color="gray", opacity=0.3)

        fig.update_layout(
            height=400,
            xaxis_title="日期",
            yaxis=dict(title="短线择时分", range=[0, 100]),
            hovermode="x unified",
        )
        st.plotly_chart(fig, use_container_width=True, key=f"timing-history-{period_choice}")


# ============== Tab 3：交易信号（执行层） ==============
with tab3:
    st.markdown("### 🎯 交易规则执行状态")

    _strat_lb = C.STRENGTH_LOOKBACK_DEFAULT  # 策略固定用默认窗口（v3.10 起 = 3 年），与顶部强度分同源
    _sr = calc_strategy_cached(df, _strat_lb, _rule_fp())
    _cur = _sr["current"]
    _params = _sr["params"]
    _pos = _cur["position"]

    st.caption(
        f"规则：{('止盈 +%.0f%%' % (_params['take_profit'] * 100)) if _params.get('take_profit') is not None else '不设固定止盈'} / "
        f"初始止损 −{abs(_params['stop_loss'])*100:.0f}% / "
        f"移动止损（浮盈达 +{_params['trail_trigger']*100:.0f}% 后止损上移到「收盘价 ×(1−{_params['trail_pct']*100:.0f}%)」，只上移）/ "
        f"持有上限 {_params['max_hold']} 个交易日 / 持仓期间不重复建仓 · "
        f"强度指数固定用 {_strat_lb} 年窗口（回测口径，不随上方窗口选择变化）· "
        f"价格基准 COMEX 黄金（GC，美元/盎司）"
    )

    # ---------- 1. 当前状态卡 ----------
    _s1, _s2, _s3 = st.columns([1, 1, 1.2], gap="medium")

    with _s1:
        _env_color = "#28a745" if _cur["env"] == "strong" else (
            "#dc3545" if _cur["env"] == "weak" else "#999999")
        st.html(f"""
        <div style="background:{_env_color}12; border:3px solid {_env_color};
                    border-radius:0.8rem; padding:0.9rem; text-align:center; height:100%;">
            <div style="font-size:0.9rem; color:#666;">环境判定</div>
            <div style="font-size:2.4rem; font-weight:bold; color:{_env_color}; line-height:1.1;">
                {_cur['strength']:.1f}
            </div>
            <div style="font-size:1rem; font-weight:600; color:{_env_color};">{_cur['env_label']}</div>
            <div style="font-size:0.85rem; color:#666; margin-top:0.3rem;">
                短线择时分 {_cur['timing']:.1f}
            </div>
        </div>
        """)

    with _s2:
        _st_color = {"信号中": "#ffc107", "持仓中": "#28a745", "空仓观望": "#999999"}.get(
            _cur["status"], "#999999")
        if _cur["status"] == "持仓中" and _pos and _pos["pnl"] < 0:
            _st_color = "#dc3545"
        _st_icon = {"信号中": "🔔", "持仓中": "📈", "空仓观望": "⏸"}.get(_cur["status"], "•")
        st.html(f"""
        <div style="background:{_st_color}12; border:3px solid {_st_color};
                    border-radius:0.8rem; padding:0.9rem; text-align:center; height:100%;">
            <div style="font-size:0.9rem; color:#666;">当前状态</div>
            <div style="font-size:1.9rem; font-weight:bold; color:{_st_color}; margin:0.2rem 0;">
                {_st_icon} {_cur['status']}
            </div>
            <div style="font-size:0.85rem; color:#333; line-height:1.4;">{_cur['status_detail']}</div>
        </div>
        """)

    with _s3:
        if _pos:
            _pnl_color = "#28a745" if _pos["pnl"] >= 0 else "#dc3545"
            if _pos.get("trail_active"):
                _trail_line = (f"<span style='color:#00838f;font-weight:bold;'>"
                               f"移动止损已生效：止损线 {_pos['sl_px']:.2f}"
                               f"（初始 {_pos['sl_px_initial']:.2f}）</span>")
            else:
                _trail_line = (f"<span style='color:#666;'>移动止损未触发：止损线仍在 "
                               f"{_pos['sl_px']:.2f}</span>")
            if _pos.get("to_tp") is not None:
                _tp_dist = (f"距止盈 {_pos['to_tp']:.2f}"
                            f"（还需 {_pos['to_tp_pct']*100:+.2f}%）")
            else:
                _tp_dist = ("<span style='color:#666;'>无固定止盈"
                            "（退出由止损 / 移动止损 / 持有上限决定）</span>")
            st.html(f"""
            <div style="background:{_pnl_color}12; border:3px solid {_pnl_color};
                        border-radius:0.8rem; padding:0.9rem; height:100%;">
                <div style="font-size:0.9rem; color:#666;">当前持仓（浮盈随金价实时变动）</div>
                <div style="font-size:2.4rem; font-weight:bold; color:{_pnl_color}; line-height:1.1;">
                    {_pos['pnl']*100:+.2f}%
                </div>
                <div style="font-size:0.85rem; color:#333;">
                    入场 {_pos['entry_px']:.2f} → 现价 {_pos['current_px']:.2f}<br/>
                    {_tp_dist}<br/>
                    距止损 {_pos['to_sl']:.2f}（缓冲 {abs(_pos['to_sl_pct'])*100:.2f}%）<br/>
                    {_trail_line}<br/>
                    已持有 {_pos['held_days']} 天 / 上限 {_pos['max_hold']} 天，剩余 {_pos['days_left']} 天
                </div>
            </div>
            """)
        else:
            _last_sig = _cur.get("last_signal_date")
            _skip_txt = (
                f"最近一次信号日 {_last_sig}（因持仓中未建仓）"
                if _cur.get("last_signal_skipped") and _last_sig
                else (f"最近一次信号日 {_last_sig}" if _last_sig else "暂无历史信号")
            )
            st.html(f"""
            <div style="background:#f1f3f5; border:3px solid #adb5bd;
                        border-radius:0.8rem; padding:0.9rem; height:100%;">
                <div style="font-size:0.9rem; color:#666;">当前持仓</div>
                <div style="font-size:1.9rem; font-weight:bold; color:#6c757d; margin:0.2rem 0;">
                    空仓
                </div>
                <div style="font-size:0.85rem; color:#333; line-height:1.4;">{_skip_txt}</div>
            </div>
            """)

    # ---------- 2. 规则固定文案 ----------
    st.markdown("#### 交易规则")
    _r1, _r2, _r3 = st.columns(3, gap="medium")

    with _r1:
        st.markdown("**入场**")
        for _line in RULE_TEXT["入场"]:
            st.markdown(f"- {_line}")

    with _r2:
        st.markdown("**出场**")
        for _line in RULE_TEXT["出场"]:
            st.markdown(f"- {_line}")

    with _r3:
        st.markdown("**纪律**")
        for _line in RULE_TEXT["纪律"]:
            st.markdown(f"- {_line}")

    st.markdown("---")

    # ---------- 3. 持仓跟踪 ----------
    st.markdown("#### 持仓跟踪")
    if _pos:
        _pos_tbl = pd.DataFrame([{
            "触发日": _pos["signal_date"].strftime("%Y-%m-%d"),
            "触发分支": _pos["branch_label"],
            "环境": _pos["env_label"],
            "强度分": round(_pos["strength_at_signal"], 1),
            "择时分": round(_pos["timing_at_signal"], 1),
            "入场日": _pos["entry_date"].strftime("%Y-%m-%d"),
            "入场价": round(_pos["entry_px"], 2),
            "现价": round(_pos["current_px"], 2),
            "浮盈": f"{_pos['pnl']*100:+.2f}%",
            "固定止盈": (round(_pos["tp_px"], 2) if _pos.get("tp_px") is not None else "不设"),
            "当前止损价": round(_pos["sl_px"], 2),
            "初始止损": round(_pos["sl_px_initial"], 2),
            "移动止损": "已生效" if _pos.get("trail_active") else "未触发",
            "持有": f"{_pos['held_days']} / 剩余 {_pos['days_left']} 天",
        }])
        st.dataframe(_pos_tbl, use_container_width=True, hide_index=True)
        st.caption("强度分 / 择时分为触发日当天的读数；持有列为「已持有天数 / 剩余可持有天数」。")
    else:
        st.info("当前空仓 —— 无入场条件满足。")

    # ---------- 4. 近期交易记录 ----------
    _trades = _sr["recent_trades"]
    st.markdown("#### 近期交易记录")
    _n_show = st.selectbox("显示最近几笔交易", [5, 10, 20], index=1,
                           key="strategy_recent_n")
    if _trades:
        _rows = []
        for _t in _trades[:_n_show]:
            _rows.append({
                "触发日": _t["signal_date"].strftime("%Y-%m-%d"),
                "入场日": _t["entry_date"].strftime("%Y-%m-%d"),
                "环境": _t["env_label"],
                "触发分支": _t["branch_label"],
                "入场价": round(_t["entry_px"], 2),
                "出场日": _t["exit_date"].strftime("%Y-%m-%d") if not _t["still_open"] else "—",
                "出场价": f"{_t['exit_px']:.2f}" if not _t["still_open"] else "—",
                "收益": f"{_t['ret']*100:+.2f}%",
                "状态": _t["status"],
                "出场原因": _t["reason"] if not _t["still_open"] else "持仓中",
            })
        st.dataframe(pd.DataFrame(_rows), use_container_width=True, hide_index=True)
    else:
        st.info("暂无交易记录。")

    _stats = _sr["stats"]
    if _stats["已平仓"]:
        st.caption(
            f"历史执行记录：共 {_stats['总笔数']} 笔（已平仓 {_stats['已平仓']} 笔）· "
            f"胜率 {_stats['胜率']*100:.1f}% · 单笔均值 {_stats['单笔均值']*100:+.2f}%"
        )
    with st.expander("📋 查看全部历史交易记录", expanded=False):
        _all_rows = []
        for _t in _sr["trades"][::-1]:
            _all_rows.append({
                "触发日": _t["signal_date"].strftime("%Y-%m-%d"),
                "入场日": _t["entry_date"].strftime("%Y-%m-%d"),
                "环境": _t["env_label"],
                "触发分支": _t["branch_label"],
                "入场价": round(_t["entry_px"], 2),
                "出场日": _t["exit_date"].strftime("%Y-%m-%d") if not _t["still_open"] else "—",
                "出场价": f"{_t['exit_px']:.2f}" if not _t["still_open"] else "—",
                "收益": f"{_t['ret']*100:+.2f}%",
                "持有天数": _t["hold"],
                "状态": _t["status"],
                "出场原因": _t["reason"] if not _t["still_open"] else "持仓中",
            })
        st.dataframe(pd.DataFrame(_all_rows), use_container_width=True, hide_index=True)

    # ---------- 5. 回测表现与信号标注（v3.8） ----------
    st.markdown("---")
    st.markdown("### 📈 回测表现与信号标注")

    _bt = calc_backtest_cached(df, _strat_lb, _rule_fp())
    _bs = _bt["summary"]
    _bh = _bt["bh"]
    _tr = _bt["trade_all"]
    _eq_all = _bt["equity"]

    st.caption(
        f"回测窗口 {_bt['window_start'].date()} ~ {_eq_all.index[-1].date()}"
        f"（{_bs['年数']:.1f} 年）· 逐日净值、空仓期收益记 0 · 不含交易成本 · "
        f"价格基准 COMEX 黄金（GC，美元/盎司）——实际下单标的 518880 会有汇率与跟踪误差"
    )

    _k1, _k2, _k3, _k4, _k5, _k6 = st.columns(6, gap="small")
    _k1.metric("年化", f"{_bs['年化']*100:+.2f}%",
               f"{(_bs['年化']-_bh['年化'])*100:+.2f}pp vs 买入持有")
    _k2.metric("夏普", f"{_bs['夏普']:.2f}", f"{_bs['夏普']-_bh['夏普']:+.2f} vs 买入持有")
    _k3.metric("最大回撤", f"{_bs['最大回撤']*100:.1f}%",
               f"{(_bs['最大回撤']-_bh['最大回撤'])*100:+.1f}pp vs 买入持有")
    _k4.metric("胜率", f"{_tr['胜率']*100:.1f}%",
               f"n={_tr['样本']}（CI {_tr['胜率CI下']*100:.0f}~{_tr['胜率CI上']*100:.0f}%）",
               delta_color="off")
    _k5.metric("在场时间", f"{_bs['在场占比']*100:.1f}%", "分母=回测窗口", delta_color="off")
    _k6.metric("累计收益", f"{_bs['总收益']*100:+.0f}%",
               f"买入持有 {_bh['总收益']*100:+.0f}%", delta_color="off")

    # ----- 5.1 净值曲线 -----
    st.markdown("#### 净值曲线：策略 vs 买入持有")
    _eq_label = st.radio("净值曲线窗口", list(_WIN_YEARS),
                         index=0, horizontal=True, key="bt_eq_win",
                         label_visibility="collapsed")
    _eq = slice_equity(_bt, _bt_win_start(_bt, _eq_label))
    # 回撤按窗口内归一净值重算（切片后的累计高点与全样本不同）
    _eq["策略回撤"] = _eq["策略净值"] / _eq["策略净值"].cummax() - 1.0
    _eq["买入持有回撤"] = _eq["买入持有净值"] / _eq["买入持有净值"].cummax() - 1.0

    _fig1 = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.68, 0.32],
                          vertical_spacing=0.05,
                          subplot_titles=("净值（窗口起点归一 = 1，绿色底纹 = 持仓期）", "回撤"))
    _fig1.add_trace(go.Scatter(x=_eq.index, y=_eq["策略净值"], name="策略",
                               line=dict(color="#1976d2", width=2.2)), row=1, col=1)
    _fig1.add_trace(go.Scatter(x=_eq.index, y=_eq["买入持有净值"], name="买入持有",
                               line=dict(color="#9e9e9e", width=1.6, dash="dot")), row=1, col=1)
    _fig1.add_trace(go.Scatter(x=_eq.index, y=_eq["策略回撤"] * 100, name="策略回撤",
                               line=dict(color="#1976d2", width=1.4), fill="tozeroy",
                               fillcolor="rgba(25,118,210,0.12)"), row=2, col=1)
    _fig1.add_trace(go.Scatter(x=_eq.index, y=_eq["买入持有回撤"] * 100, name="买入持有回撤",
                               line=dict(color="#9e9e9e", width=1.2, dash="dot")), row=2, col=1)
    for _t in _bt["trades"]:
        if _t["entry_date"] >= _eq.index[0]:
            _fig1.add_vrect(x0=_t["entry_date"], x1=_t["exit_date"],
                            fillcolor="rgba(40,167,69,0.09)", line_width=0, row=1, col=1)
    _fig1.update_yaxes(title_text="净值", row=1, col=1)
    _fig1.update_yaxes(title_text="回撤 %", row=2, col=1)
    _fig1.update_layout(height=520, margin=dict(l=10, r=10, t=40, b=10),
                        hovermode="x unified", legend=dict(orientation="h", y=1.13))
    st.plotly_chart(_fig1, use_container_width=True, key=f"bt-equity-{_eq_label}")

    # ----- 5.2 历史买卖信号 -----
    st.markdown("#### 历史买卖信号与最新信号")
    _sig_label = st.radio("信号图窗口", ["近 2 年", "近 5 年", "近 10 年", "全样本"],
                          index=1, horizontal=True, key="bt_sig_win",
                          label_visibility="collapsed")
    _sig_start = _bt_win_start(_bt, _sig_label)
    _px = _bt["price"].loc[_sig_start:]
    _win_tr = [t for t in _bt["trades"] if t["entry_date"] >= _sig_start]

    _fig2 = go.Figure()
    _fig2.add_trace(go.Scatter(x=_px.index, y=_px, name="金价 GC",
                               line=dict(color="#f9a825", width=2)))
    for _t in _win_tr:
        _fig2.add_vrect(x0=_t["entry_date"], x1=_t["exit_date"],
                        fillcolor="rgba(40,167,69,0.11)", line_width=0)
    if _win_tr:
        _fig2.add_trace(go.Scatter(
            x=[t["entry_date"] for t in _win_tr],
            y=[t["entry_px"] for t in _win_tr],
            mode="markers", name="买入",
            marker=dict(symbol="triangle-up", size=13, color="#2e7d32",
                        line=dict(color="white", width=1)),
            customdata=[[t["branch_label"]] for t in _win_tr],
            hovertemplate="买入 %{x|%Y-%m-%d} @ %{y:.2f}<br>%{customdata[0]}<extra></extra>"))
    for _reason, _color, _name in [("止盈", "#c62828", "止盈出场"),
                                   ("止损", "#6a1b9a", "止损出场"),
                                   ("移动止损", "#00838f", "移动止损出场"),
                                   ("到期", "#546e7a", "到期出场")]:
        _sub = [t for t in _win_tr if t["reason"] == _reason and not t["still_open"]]
        if not _sub:
            continue
        _fig2.add_trace(go.Scatter(
            x=[t["exit_date"] for t in _sub],
            y=[t["exit_px"] for t in _sub],
            mode="markers", name=_name,
            marker=dict(symbol="triangle-down", size=12, color=_color,
                        line=dict(color="white", width=1)),
            customdata=[[f"{t['ret']*100:+.2f}%", t["hold"]] for t in _sub],
            hovertemplate=(f"{_name} %{{x|%Y-%m-%d}} @ %{{y:.2f}}<br>"
                           "收益 %{customdata[0]} · 持有 %{customdata[1]} 天<extra></extra>")))

    # 最新信号竖线标注
    _lsd = _cur.get("last_signal_date")
    if _lsd is not None:
        _lsd_ts = pd.Timestamp(_lsd)
        if _lsd_ts >= _sig_start:
            _fig2.add_vline(x=_lsd_ts, line_width=1.6, line_dash="dash", line_color="#ef6c00")
            _note = ("最新信号日（未建仓：当时在持仓中）" if _cur.get("last_signal_skipped")
                     else "最新信号日")
            _fig2.add_annotation(
                x=_lsd_ts, y=float(_px.max()), text=f"{_note} {_lsd}", showarrow=False,
                xanchor="right", yanchor="top", font=dict(color="#ef6c00", size=12),
                bgcolor="rgba(255,243,224,0.92)", bordercolor="#ef6c00",
                borderwidth=1, borderpad=3)
    # 当前持仓标注
    if _pos:
        _fig2.add_annotation(
            x=_pos["entry_date"], y=_pos["entry_px"], showarrow=True, arrowhead=2,
            arrowcolor="#2e7d32", ax=0, ay=-40,
            text=f"当前持仓 {_pos['entry_px']:.2f} → {_pos['current_px']:.2f}"
                 f"（{_pos['pnl']*100:+.2f}%）",
            font=dict(color="#2e7d32", size=12),
            bgcolor="rgba(232,245,233,0.92)", bordercolor="#2e7d32", borderwidth=1, borderpad=3)

    _fig2.update_yaxes(title_text="美元/盎司")
    _fig2.update_layout(height=460, margin=dict(l=10, r=10, t=40, b=10),
                        hovermode="x unified", legend=dict(orientation="h", y=1.12))
    st.plotly_chart(_fig2, use_container_width=True, key=f"bt-signals-{_sig_label}")

    _n_open = sum(1 for t in _win_tr if t["still_open"])
    st.caption(
        f"窗口内 {_px.index[0].date()} ~ {_px.index[-1].date()}：{len(_win_tr)} 笔交易"
        + (f"（其中 {_n_open} 笔持仓中）" if _n_open else "")
        + f" · 当前状态 {_cur['status']}"
        + (f"，最新信号日 {_lsd}" if _lsd else "")
        + ("（因当时持仓被跳过）" if _cur.get("last_signal_skipped") else "")
    )

    # ----- 5.3 分年 -----
    st.markdown("#### 分年收益：策略 vs 买入持有")
    _yr = _bt["yearly"]
    _fig3 = go.Figure()
    _fig3.add_trace(go.Bar(x=_yr["年"], y=_yr["策略"] * 100, name="策略",
                           marker_color="#1976d2"))
    _fig3.add_trace(go.Bar(x=_yr["年"], y=_yr["买入持有"] * 100, name="买入持有",
                           marker_color="#bdbdbd"))
    _fig3.update_layout(barmode="group", height=380, margin=dict(l=10, r=10, t=30, b=10),
                        yaxis_title="年度收益 %", hovermode="x unified",
                        legend=dict(orientation="h", y=1.12))
    st.plotly_chart(_fig3, use_container_width=True, key="bt-yearly")

    _up = _yr[_yr["买入持有"] > 0]
    _dn = _yr[_yr["买入持有"] <= 0]
    _w_up = int((_up["超额"] > 0).sum())
    _w_dn = int((_dn["超额"] > 0).sum())
    st.caption(
        f"共 {len(_yr)} 年，跑赢买入持有 {int((_yr['超额'] > 0).sum())} 年 · "
        f"金价上涨年 {len(_up)} 个里跑赢 {_w_up} 个，"
        f"金价下跌/持平年 {len(_dn)} 个里跑赢 {_w_dn} 个"
    )

    # ----- 5.4 细分维度 -----
    st.markdown("#### 细分维度")
    _d1, _d2 = st.columns(2, gap="medium")
    with _d1:
        st.markdown("**出场原因分布**")
        st.dataframe(
            _fmt_df(_bt["reason"], {"笔数": "int", "占比": "pct",
                                    "单笔均值": "pct_signed", "平均持有天数": "days"}),
            use_container_width=True, hide_index=True)
    with _d2:
        st.markdown("**交易成本敏感性（单边）**")
        st.dataframe(
            _fmt_df(_bt["cost"], {"年化": "pct_signed", "夏普": "num2",
                                  "最大回撤": "pct", "Calmar": "num2"}),
            use_container_width=True, hide_index=True)

    st.markdown("**分支表现（强环境 vs 弱环境）**")
    st.dataframe(
        _fmt_df(_bt["branch"], {"笔数": "int", "胜率": "pct", "单笔均值": "pct_signed",
                                "盈亏比": "num2", "平均持有天数": "days",
                                "平均盈利": "pct_signed", "平均亏损": "pct_signed"}),
        use_container_width=True, hide_index=True)

    st.markdown("**分窗口对比**")
    st.dataframe(
        _fmt_df(_bt["windows"], {"笔数": "int", "胜率": "pct", "单笔均值": "pct_signed",
                                 "策略年化": "pct_signed", "策略夏普": "num2",
                                 "策略回撤": "pct", "在场占比": "pct",
                                 "BH年化": "pct_signed", "BH夏普": "num2", "BH回撤": "pct"}),
        use_container_width=True, hide_index=True)

    st.caption(
        "口径说明：① 触价成交假设——收盘价触及止损线即按该价成交，无日内数据、不含滑点；"
        "①b 不设固定止盈，退出只由初始止损 / 移动止损 / 持有上限决定；"
        "② 移动止损按每日收盘价上移止损线，同样是收盘触价成交，实盘需每日收盘后更新条件单；"
        "③ 回测标的是 GC 期货而非 518880，未计入汇率、跟踪误差与场内溢价；"
        "④ 在场占比的分母是所选回测窗口，不是数据全跨度；"
        "⑤ 出场原因分布只统计已平仓笔数；上方指标与分支/窗口表的分母是全部笔数"
        "（含未平仓那笔，按最新收盘价计价）。"
    )


# ============== 数据自动更新状态 ==============
st.markdown("---")
st.markdown("### 🔄 数据自动更新状态")

if status["fresh"]:
    st.success(f"✓ 数据新鲜：{status['updated_at'].strftime('%Y-%m-%d %H:%M:%S')}（{status['age_hours']:.1f} 小时前）")
else:
    st.warning(f"⚠ 数据较旧（{status['age_hours']:.1f} 小时前）")

# 数据源 + 上次失败原因（如实暴露，不再静默）
_src_label = {"hengsheng": "恒生金融数据库", "akshare": "多源（新浪 / 东财 / 中债 / ECB）",
              "cache": "本地缓存", "unknown": "未知"}
# 各指标级来源的展示名
_SRC_LABEL = {
    "hengsheng": "恒生",
    "hengsheng_archive": "恒生归档",
    "sina_futures": "新浪外盘",
    "akshare_sina": "新浪美股",
    "em_datacenter": "东财数据中心",
    "akshare_bond": "akshare 美债",
    "akshare_em": "东财期货",
    "akshare_em_fx": "东财外汇",
    "frankfurter": "ECB 汇率",
    None: "沿用旧值",
}
st.caption(f"📡 当前数据源：**{_src_label.get(status.get('source'), status.get('source'))}**"
           + (f"　·　上次成功拉取：{status.get('last_success_at')}"
              if status.get("last_success_at") else ""))
if status.get("last_error"):
    st.error(f"⚠ 上次自动拉取失败（{status.get('last_error_at')}）：{status['last_error']}")
_partial = status.get("partial_errors") or {}
if _partial:
    st.warning("⚠️ 本次刷新有指标的所有候选源均失败，已沿用缓存旧值："
               + "；".join(f"{k}（{str(v)[:120]}）" for k, v in _partial.items()))
_integ = status.get("integrity") or {}
if _integ and not _integ.get("ok", True):
    _fz = _integ.get("freezes") or []
    st.error("🚨 数据完整性告警：检测到价格序列被冻结（历史上有过 1990-2000 年段的假数据，"
             "会伪造出 ±25% 的假跳空）。以下区段数值长期不变，请勿据此解读历史指标："
             + "；".join(f"{p.get('列')} {p.get('起')}~{p.get('止')}（连续{p.get('连续天数')}天）"
                        for p in _fz))

col1, col2, col3 = st.columns([1, 1, 4])
with col1:
    if st.button("🔄 立即刷新", type="primary"):
        with st.spinner("正在拉取最新数据..."):
            try:
                import data_auto
                data_auto.fetch_all(force=True)
                _st = data_auto.get_update_status()
                if _st.get("last_error"):
                    st.session_state["_refresh_msg"] = (
                        "err", f"✗ 刷新失败：{_st['last_error']}")
                else:
                    st.cache_data.clear()
                    st.session_state["_refresh_msg"] = (
                        "ok", f"✓ 已更新（源：{_src_label.get(_st.get('source'), _st.get('source'))}）")
            except Exception as _e:
                st.session_state["_refresh_msg"] = ("err", f"✗ 刷新失败：{type(_e).__name__}: {str(_e)[:300]}")
        st.rerun()

with col2:
    _nxt = 24 - status["age_hours"]
    st.caption(f"下次自动检查：{max(0, _nxt):.1f} 小时后")

# 上次刷新结果（按钮处理后 rerun 带回）
if "_refresh_msg" in st.session_state:
    _kind, _txt = st.session_state.pop("_refresh_msg")
    if _kind == "ok":
        st.success(_txt)
    else:
        st.error(_txt)

# 数据明细
with st.expander("📋 查看 9 个核心指标最新值", expanded=False):
    last = df.iloc[-1]
    _prov = status.get("provenance") or {}
    _detail_rows = [
        ("COMEX 黄金（美元/盎司）", "GC", f"{last['GC']:.2f}"),
        ("DXY", "DXY", f"{last['DXY']:.2f}"),
        ("10Y 美债", "US10Y", f"{last['US10Y']:.4f}%"),
        ("SP500", "SP500", f"{last['SP500']:.2f}"),
        ("COMEX 铜（美元/磅）", "CU", f"{last['CU']:.4f}"),
        ("WTI 原油（美元/桶）", "WTI", f"{last['WTI']:.2f}"),
        ("10Y TIPS", "TIPS10Y",
         f"{last['TIPS10Y']:.4f}%" if pd.notna(last.get('TIPS10Y')) else "-"),
        ("30Y 美债", "US30Y",
         f"{last['US30Y']:.4f}%" if pd.notna(last.get('US30Y')) else "-"),
        ("2Y 美债", "US2Y",
         f"{last['US2Y']:.4f}%" if pd.notna(last.get('US2Y')) else "-"),
    ]
    _asof_col, _src_col = [], []
    for _name, _key, _val in _detail_rows:
        _p = _prov.get(_key) or {}
        _asof = _p.get("last_real") or "-"
        _src = _p.get("source") or "-"
        if _src == "hengsheng_archive":
            _asof = f"{_asof}（归档）" if _asof != "-" else "归档"
        _asof_col.append(_asof)
        _src_col.append(_SRC_LABEL.get(_src, _src if _src != "-" else "沿用旧值"))
    detail = pd.DataFrame({
        "指标": [r[0] for r in _detail_rows],
        "数值": [r[2] for r in _detail_rows],
        "更新至": _asof_col,
        "来源": _src_col,
    })
    st.dataframe(detail, use_container_width=True, hide_index=True)
    _arch_stale = [f"{r[0]}（更新至 {(_prov.get(r[1]) or {}).get('last_real')}）"
                   for r in _detail_rows
                   if (_prov.get(r[1]) or {}).get("source") == "hengsheng_archive"]
    if _arch_stale:
        st.caption("ℹ️ 以下指标为恒生归档延续值（当前无免费数据源，已停更），"
                   "不参与强度指数计算：" + "、".join(_arch_stale))
    _failed = [r[0] for r in _detail_rows
               if (_prov.get(r[1]) or {}).get("ok") is False]
    if _failed:
        st.warning("⚠️ 以下指标本次拉取全部候选源失败，已沿用缓存中的旧值："
                   + "、".join(_failed))
    _lag = [f"{r[0]}" for r in _detail_rows
            if ((_prov.get(r[1]) or {}).get("last_real"))
            and (_prov.get(r[1]) or {})["last_real"] < str(df.index[-1].date())
            and (_prov.get(r[1]) or {}).get("source") != "hengsheng_archive"]
    if _lag:
        st.caption(f"ℹ️ 下列指标的「更新至」早于表格末日 {df.index[-1].date()}，"
                   "属不同市场交易日历差异，非数据缺失：" + "、".join(_lag))

st.markdown("---")
st.caption(f"⚠️ 本面板仅供决策参考，不构成投资建议。"
           f"数据源：{_src_label.get(status.get('source'), status.get('source'))}（自动更新）。"
           "v3.12 三视图：市场强度指数（7 指标 / 3 维度 / 3 年分位 / 需 7 成分齐备）+ 短线择时指数（5 指标 / U 型）"
           "+ 交易信号执行层（双指数策略规则跟踪 + 回测表现与信号标注）。")