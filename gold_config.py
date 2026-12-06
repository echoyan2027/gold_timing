"""gold-dashboard 全局配置 v3.2

v3.2 重大变更：评分机制改为连续强度指数 0-100
- 删除了 v2 的分档评分（A/B/G 加权汇总到 -7~+7）
- 删除了 v3.0 的双框架并列
- 删除了 v3.1 的回测模块
- 新增 0-100 强度指数，按 R² 赋权（基于前期回归研究）

数据快照（2026-10-16）：
- COMEX 黄金 4177 美元/盎司 · DXY 101.78
- 10Y-2Y 利差 0.30% · TIPS 2.74% · 30Y 5.63%
- 30Y-10Y 期限溢价代理 0.54%（5 年分位 75%）
"""
from pathlib import Path

# ============== 路径 ==============
PROJECT_DIR = Path(__file__).parent
DATA_DIR = PROJECT_DIR / "data"
GOLD_DIR = DATA_DIR / "gold"
MACRO_DIR = DATA_DIR / "macro"

# ============== 数据文件 ==============
# 核心价格：COMEX GC00Y 黄金期货主力合约（美元/盎司）
GOLD_FILE = GOLD_DIR / "GC00Y.xlsx"
# 辅助价格：518880 华安黄金 ETF 业绩基准（人民币/份），仅作 cross-reference
CNY_GOLD_FILE = GOLD_DIR / "518880.xlsx"
MACRO_FILES = {
    "DXY":   MACRO_DIR / "DXY.xlsx",
    "US10Y": MACRO_DIR / "US10Y.xlsx",
    "SP500": MACRO_DIR / "SP500.xlsx",
    "CU":    MACRO_DIR / "CU.xlsx",
    "T10Y":  MACRO_DIR / "T10Y.xlsx",
}

# 期限溢价代理：30Y-10Y 利差
TERM_PREMIUM_PROXY = "30Y-10Y"

# ============== 历史回放窗口 ==============
HISTORY_YEARS = 5

# ============== 市场强度指数（v3.4） ==============
# 设计：每个指标标准化到 0-100 分位，按"对黄金的方向"映射成"利多热分"
#       然后按维度分组，类内平分，50 基准 + 净推动加权
#
# v3.2.1 修订：
#   1. 三大维度（利率定价线 / 美元定价线 / 相对定价线）各占 1/3 权重
#   2. 类内平分到每个指标
#   3. 显式标注方向语义（正向/负向），UI 上用颜色区分
#
# v3.4 修订（命名 + 计分口径）：
#   1. 更名："情绪指数" → "市场强度指数"
#      原因：实测（2018 至今）各档位后续呈动量逻辑，"情绪"会误导成逆向信号
#   2. 计分改为 50 基准加减分：强度分 = 50 + Σ(热分 − 50) × 权重
#      （与原"热分加权平均"数学完全等价，但负向语义显式可见）
#
# 强度指数方向：高 = 黄金相对强势（宏观有利 + 相对定价强）
#               低 = 黄金相对弱势（宏观压制 + 相对定价弱）
#               ⚠️ 不承载买卖含义——高≠该买/该卖，实测呈动量逻辑
#
# 方向语义：
#   "high_is_hot"  = 指标高 → 黄金"强度热"（分位直接用，标"正向"）
#   "high_is_cold" = 指标高 → 黄金"强度冷"（分位用 100-原分位 反转，标"负向"）
#   "low_is_hot"   = 指标低 → 黄金"强度热"（分位用 100-原分位，标"负向"）
STRENGTH_CONFIG = [
    # (指标 key, 方向, 维度, 中文名, 说明)
    # === 利率定价线（A 维度）：3 个指标各占 1/9 ===
    ("spread_10y_2y",       "high_is_hot",  "A",  "10Y-2Y 利差",   "利差大=黄金强"),
    ("US10Y",               "high_is_cold", "A",  "10Y 美债",      "利率高=黄金弱"),
    ("term_premium_30y10y", "high_is_hot",  "A",  "30Y-10Y 期限溢价", "期限溢价高=黄金强"),
    # === 美元定价线（B 维度）：DXY 占 1/3 ===
    ("DXY",                 "high_is_cold", "B",  "美元指数",      "美元强=黄金弱"),
    # === 相对定价线（G 维度）：3 个比率各占 1/9 ===
    ("gold_sp500",          "high_is_hot",  "G",  "金/股比",      "黄金相对股票贵"),
    ("gold_oil",            "high_is_hot",  "G",  "金/油比",      "黄金相对能源贵"),
    ("gold_copper",         "high_is_hot",  "G",  "金/铜比",      "黄金相对工业品贵"),
]

# 三大维度配置（v3.2.1 核心）
STRENGTH_DIMENSIONS = {
    "A": {
        "name": "利率定价线",
        "weight": 1/3,
        "desc": "10Y-2Y 利差 / 10Y 美债 / 30Y-10Y 期限溢价",
        "color": "#4169e1",  # 蓝
    },
    "B": {
        "name": "美元定价线",
        "weight": 1/3,
        "desc": "DXY 美元指数",
        "color": "#28a745",  # 绿
    },
    "G": {
        "name": "相对定价线",
        "weight": 1/3,
        "desc": "金/股比 / 金/油比 / 金/铜比",
        "color": "#daa520",  # 金黄
    },
}

# 显式排除的指标（绝对值/低 R²/伪相关）
STRENGTH_EXCLUDE_KEYS = ["US30Y", "TIPS10Y", "CU"]

# 交易信号区间（5 档）
# v3.3.1 修订：action 改为中性状态描述（不再写"买入/卖出"指令）
#   原因：实测（2018 至今）显示各档位后续表现呈"动量逻辑"而非"逆向逻辑"——
#   极弱后 60 日胜率仅 42.1%（比随机差），极偏强后 20 日均涨 +1.12%（最好）。
#   写"低买高卖"会给出与数据相悖的指引，故改为描述状态、把判断权交给使用者。
#   实测胜率表在面板上实时计算展示（见 app.py _band_performance_table）
#
# signal 语义：weak（弱势区）/ neutral（震荡区）/ strong（强势区）
STRENGTH_BANDS = [
    (0,   20,  "极弱", "强度极弱 · 弱势延续风险高", "weak",    "#dc3545"),
    (20,  40,  "偏弱",   "强度偏弱 · 弱势延续风险高", "weak",    "#e57373"),
    (40,  60,  "中性",   "强度中性 · 无方向性信号",   "neutral", "#ffc107"),
    (60,  80,  "偏强",   "强度偏强 · 动量延续占优",   "strong",  "#85d98d"),
    (80,  101, "极偏强", "强度极强 · 警惕涨幅收敛",   "strong",  "#28a745"),
]

# 强度指数滚动分位窗口（v3.2.1 新增：用户可切换 3/5/10/全样本）
# 数据范围 2013-01-01 ~ 2026-10-16（≈13.8 年），"全样本" = expanding
STRENGTH_LOOKBACK_OPTIONS = [3, 5, 10, "全样本"]
# v3.10（2026-12-05）：默认窗口 5 年 → 3 年。
# 依据 research/step25_lookback_oos.py 严格前推（7 个 5 年块、测试块 = 第 2~7 块、embargo 60 日）：
#   固定 3 年在样本外（2000-2026）Calmar 0.439 / 夏普 0.939 / 回撤 −18.60%，
#   固定 5 年 Calmar 0.417 / 夏普 0.899 / 回撤 −18.60% —— 三项均不劣，逐块 4/6 更优。
#   提升幅度约等于权重扰动噪音的一个标准差（step23 实测 std 0.035~0.052），不称其为显著。
# 面板顶部强度分与策略回测口径必须同源，故两处默认值一起改。
STRENGTH_LOOKBACK_DEFAULT = 3
# 兼容旧字段：跟随默认值（3 年）
STRENGTH_LOOKBACK_DAYS = STRENGTH_LOOKBACK_DEFAULT * 252

# ============== 兼容旧字段（v3.0 配置，R-001 单一来源仍生效） ==============
# 综合判定阈值（v2 三处矛盾的统一版本——v3.2 不再使用，但保留供外部引用）
STRATEGY_BANDS = [
    (3,    999,  "偏多", "可考虑加仓或重仓持有"),
    (-2,    2,   "中性", "持有或观望"),
    (-999, -3,  "偏空", "考虑减仓或清仓"),
]
TACTICAL_BANDS = [
    (3,    999,  "加仓", "择机加仓或加仓持有"),
    (-2,    2,   "持有", "持有或观望"),
    (-999, -3,  "减仓", "择机减仓或清仓"),
]
STRATEGY_LABEL = {"偏多": "🟢 偏多", "中性": "🟡 中性", "偏空": "🔴 偏空"}
TACTICAL_LABEL = {"加仓": "🟢 加仓", "持有": "🟡 持有", "减仓": "🔴 减仓"}

# ============== 旧指标参数（v3.0 兼容用，v3.2 不再使用） ==============
S1_CONFIG = {"dxy_neutral": 100, "dxy_bullish": 95, "dxy_bearish": 105, "dxy_trend_window": 120,
            "tnx_neutral": 3.5, "tnx_bullish": 2.5, "tnx_bearish": 4.5, "tnx_trend_window": 120}
S2_CONFIG = {"lookback_years": 5, "ratio_bullish_pct": 30, "ratio_bearish_pct": 70}
S3_CONFIG = {"lookback_5y_pct": 50, "lookback_10y_pct": 50,
            "drawdown_buy_threshold": 0.15, "drawdown_sell_threshold": -0.05}
A_FRAMEWORKS = {
    "教科书（实际利率主导）": {},
    "期限溢价（v3 默认）": {},
}
DEFAULT_A_FRAMEWORK = "期限溢价（v3 默认）"
A_PCT_LOW = 30
A_PCT_HIGH = 70
T1_CONFIG = {"mom_lookback": 20, "ma_short": 20, "ma_long": 60, "rsrs_n": 18, "rsrs_m": 600, "rsrs_bull": 0.7, "rsrs_bear": -0.7}
T2_CONFIG = {"bb_period": 20, "bb_std": 2, "vol_lookback": 20, "vol_history_years": 5,
            "pctb_oversold": 0.1, "pctb_overbought": 0.9, "vol_high_pct": 70}
T3_CONFIG = {"history_years": 5, "crash_threshold": -0.03, "crash_window_days": 5,
            "consecutive_drop_buy": 5, "consecutive_rise_sell": 8}
T4_CONFIG = {"corr_window": 60, "corr_negative_strong": -0.3, "cu_gold_history_years": 5,
            "cu_gold_bullish_pct": 30, "cu_gold_bearish_pct": 70}
POSITION_MATRIX = {
    ("偏多", "加仓"): (70, 90), ("偏多", "持有"): (60, 80), ("偏多", "减仓"): (50, 70),
    ("中性", "加仓"): (40, 60), ("中性", "持有"): (40, 50), ("中性", "减仓"): (30, 40),
    ("偏空", "加仓"): (20, 30), ("偏空", "持有"): (15, 25), ("偏空", "减仓"): (0, 10),
}
POSITION_NOTE = "v2 占位参数，v3.2 改为强度指数后此映射不再使用"