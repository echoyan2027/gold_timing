"""data_integrity.py — 数据完整性检查（2026-11-28 新增）

背景：2026-11-28 发现面板缓存 all_indicators.csv 的 GC/CU/DXY/SP500 从
1990-12-18 起被"冻结"（连续上千天数值不变），GC 在 2000-12-01 因此产生
−27.78% 的假跳空。污染在缓存写入链路里静默传播了很长时间，没有任何告警。

本模块提供**可复用的冻结段检测**，接到刷新流程里：
  - 检测到价格序列连续不变 → 判定为污染（价格序列不可能连续上千天一样）
  - 结果写进 meta.json，页面「数据自动更新状态」区直接显示
  - 不阻断刷新（避免因检测本身导致刷新失败），但绝不静默

判定口径：
  - 连续不变天数 ≥ min_len 即报警
  - 周频指标（US2Y/US30Y）允许少量重复
  - TIPS10Y 豁免：恒生源已停更，值是"归档延续值"，天然会长期不变
"""
import numpy as np
import pandas as pd

# 各列允许的最大"连续不变"天数（超出即视为污染）
FREEZE_TOLERANCE = {
    "US2Y": 45,       # 周频 → 工作日展开后最多重复一周多
    "US30Y": 45,      # 同上
    "TIPS10Y": 10**6, # 豁免：恒生源停更，值为归档延续
}
DEFAULT_MIN_LEN = 25


def freeze_runs(s: pd.Series, min_len: int = DEFAULT_MIN_LEN) -> list:
    """找出连续值不变的区间

    Returns: [(start, end, n_days, value), ...]
    """
    s = pd.to_numeric(s, errors="coerce").dropna()
    if len(s) == 0:
        return []
    grp = (s != s.shift()).cumsum()
    out = []
    for _, g in s.groupby(grp):
        if len(g) >= min_len:
            out.append((g.index[0], g.index[-1], len(g), float(g.iloc[0])))
    return out


def check_freezes(df: pd.DataFrame, min_len: int = DEFAULT_MIN_LEN) -> list:
    """逐列扫描冻结段，返回超过该列容忍度的污染列表"""
    problems = []
    for col in df.columns:
        tol = FREEZE_TOLERANCE.get(col, min_len)
        if tol >= 10 ** 6:
            continue
        for st, en, n, v in freeze_runs(df[col], min_len=min_len):
            if n > tol:
                problems.append({
                    "列": col, "起": str(st.date()), "止": str(en.date()),
                    "连续天数": int(n), "冻结值": v, "容忍度": int(tol),
                })
    return problems


def check_dataframe(df: pd.DataFrame) -> dict:
    """整体体检

    Returns:
        {"ok": bool, "freezes": [...], "coverage": {列: (起, 止, n)}}
    """
    problems = check_freezes(df)
    coverage = {}
    for col in df.columns:
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        if len(s):
            coverage[col] = (str(s.index[0].date()), str(s.index[-1].date()), int(len(s)))
        else:
            coverage[col] = (None, None, 0)
    return {"ok": not problems, "freezes": problems, "coverage": coverage}


def check_cache(path) -> dict:
    """检查一个缓存 CSV 文件"""
    from pathlib import Path
    p = Path(path)
    if not p.exists():
        return {"ok": False, "freezes": [], "coverage": {}, "error": "文件不存在"}
    try:
        df = pd.read_csv(p, index_col=0, parse_dates=True).sort_index()
    except Exception as e:
        return {"ok": False, "freezes": [], "coverage": {},
                "error": f"{type(e).__name__}: {e}"}
    res = check_dataframe(df)
    res["file"] = p.name
    res["rows"] = int(len(df))
    res["range"] = [str(df.index.min().date()), str(df.index.max().date())]
    return res


if __name__ == "__main__":
    import sys
    from pathlib import Path
    base = Path(__file__).resolve().parent
    for f in [base / "data" / "auto" / "all_indicators.csv",
              base / "data" / "auto" / "hengsheng_archive.csv",
              base / "research" / "data" / "clean_base.csv"]:
        if not f.exists():
            continue
        r = check_cache(f)
        print("=" * 70)
        print(f"{r['file']}  {r.get('rows')} 行  {r.get('range')}")
        print(f"  完整性: {'✓ 通过' if r['ok'] else '✗ 发现 ' + str(len(r['freezes'])) + ' 处污染'}")
        for p in r["freezes"]:
            print(f"    {p['列']:9s} {p['起']} ~ {p['止']}  {p['连续天数']:5d} 天  值={p['冻结值']}")
