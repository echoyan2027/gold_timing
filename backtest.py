# -*- coding: utf-8 -*-
"""backtest.py · 面板交易规则回测计算层（净值曲线 / 细分维度）

与 strategy.py 的分工：
    strategy.py  —— 信号 + 逐笔撮合（执行层，唯一规则实现）
    backtest.py  —— 把逐笔结果变成净值曲线和细分统计（评估层）
    本模块不重新实现任何交易规则，只消费 strategy.calc_strategy() 的 trades 序列。

与 research/step15_panel_backtest.py 的关系：
    step15 是命令行报告脚本，直接 import 本模块，不重复实现。

口径约定（面板与 step15 共用，改动必须同步）：
    · 持仓区间 = (entry_date, exit_date]：entry_date 收盘建仓，exit_date 按成交价平仓
    · 中间各日用收盘价逐日收益，平仓日用「成交价 / 前一日收盘」，
      连乘后恰好等于该笔 exit_px / entry_px - 1，与逐笔口径严格一致
    · 空仓期收益记 0（不是跳过），所以夏普/回撤按日频算，含在场时间的影响
    · 在场占比的分母必须标注窗口起点
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import strategy as SG


# ============== 基础统计 ==============
def wilson(p, n, z=1.96):
    """Wilson 置信区间（胜率用，样本小时比正态近似稳）"""
    if n == 0:
        return (np.nan, np.nan)
    p = min(max(p, 0.0), 1.0)
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def daily_equity(price: pd.Series, trades: list, cost_bps: float = 0.0):
    """把逐笔交易摊到日频，得到逐日策略收益 / 净值 / 持仓标记。

    Returns:
        (r, eq, held) —— 日收益 Series、净值 Series、是否持仓 bool Series
    """
    px = price.dropna()
    idx = px.index
    r = pd.Series(0.0, index=idx)
    held = pd.Series(False, index=idx)
    c = cost_bps / 10000.0
    for t in trades:
        if t["entry_date"] not in idx or t["exit_date"] not in idx:
            continue                      # 窗口切片后落在窗口外的交易
        i0 = idx.get_loc(t["entry_date"])
        i1 = idx.get_loc(t["exit_date"])
        if i1 > i0:
            for j in range(i0 + 1, i1):
                r.iloc[j] = px.iloc[j] / px.iloc[j - 1] - 1.0
            r.iloc[i1] = t["exit_px"] / px.iloc[i1 - 1] - 1.0
            held.iloc[i0 + 1:i1 + 1] = True
            r.iloc[i0] -= c              # 建仓成本
            r.iloc[i1] -= c              # 平仓成本
        else:                            # 建仓当日即平仓（极罕见）
            r.iloc[i0] += t["ret"] - 2 * c
            held.iloc[i0] = True
    eq = (1.0 + r).cumprod()
    return r, eq, held


def daily_stats(r: pd.Series, eq: pd.Series, held: pd.Series, label: str = "") -> dict:
    """日频口径的绩效（空仓期计 0 收益）"""
    if len(eq) < 2:
        return {"标签": label, "样本": 0}
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    total = float(eq.iloc[-1] - 1.0)
    ann = eq.iloc[-1] ** (1.0 / yrs) - 1.0 if yrs > 0 else np.nan
    vol = float(r.std(ddof=1) * np.sqrt(252))
    sharpe = ann / vol if vol > 0 else np.nan
    mdd = float((eq / eq.cummax() - 1.0).min())
    return {
        "标签": label, "年化": ann, "波动": vol, "夏普": sharpe,
        "最大回撤": mdd, "Calmar": ann / abs(mdd) if mdd < 0 else np.nan,
        "总收益": total, "年数": yrs, "在场占比": float(held.mean()),
    }


def trade_stats(trades: list, label: str = "") -> dict:
    """逐笔口径（含逐笔复利净值，与回测报告可比）"""
    if not trades:
        return {"标签": label, "样本": 0}
    rets = np.array([t["ret"] for t in trades], dtype=float)
    wins, losses = rets[rets > 0], rets[rets < 0]
    avg_hold = float(np.mean([t["hold"] for t in trades]))
    pf = (wins.sum() / abs(losses.sum())) if len(losses) and abs(losses.sum()) > 0 else np.nan
    eq = (1 + pd.Series(rets, index=pd.DatetimeIndex([t["exit_date"] for t in trades]))).cumprod()
    yrs = max((eq.index[-1] - eq.index[0]).days / 365.25, 1e-9)
    total = float(eq.iloc[-1] - 1.0)
    ann = (1 + total) ** (1 / yrs) - 1 if total > -1 else np.nan
    vol = float(rets.std(ddof=1) * np.sqrt(252 / max(avg_hold, 1))) if len(rets) > 2 else np.nan
    wr = float((rets > 0).mean())
    lo, hi = wilson(wr, len(rets))
    return {
        "标签": label, "样本": len(rets), "胜率": wr, "胜率CI下": lo, "胜率CI上": hi,
        "均值": float(rets.mean()), "中位数": float(np.median(rets)),
        "平均胜": float(wins.mean()) if len(wins) else np.nan,
        "平均负": float(losses.mean()) if len(losses) else np.nan,
        "盈亏比": float(pf) if pd.notna(pf) else np.nan,
        "平均持有天数": avg_hold, "总收益": total, "年化": ann,
        "夏普": ann / vol if vol and vol > 0 else np.nan,
        "最大回撤": float((eq / eq.cummax() - 1).min()),
    }


def buy_hold(price: pd.Series, start=None, end=None) -> dict:
    """买入持有对照（与策略同窗口）"""
    p = price.loc[start:end].dropna() if (start or end) else price.dropna()
    if len(p) < 30:
        return {}
    r = p.pct_change().dropna()
    eq = (1 + r).cumprod()
    yrs = (p.index[-1] - p.index[0]).days / 365.25
    ann = eq.iloc[-1] ** (1 / yrs) - 1
    vol = r.std() * np.sqrt(252)
    mdd = float((eq / eq.cummax() - 1).min())
    return {"年化": ann, "波动": vol, "夏普": ann / vol if vol > 0 else np.nan,
            "最大回撤": mdd, "Calmar": ann / abs(mdd) if mdd < 0 else np.nan,
            "总收益": float(eq.iloc[-1] - 1), "日胜率": float((r > 0).mean())}


# ============== 窗口切片 ==============
def slice_equity(bt: dict, start) -> pd.DataFrame:
    """按窗口切片并把净值重新归一到 1（用于画图，不影响统计口径）

    始终返回副本——调用方会就地改写回撤列，不能污染缓存里的原始序列。
    """
    out = bt["equity"].loc[start:].copy()
    if len(out) < 2:
        return out
    for col in ("策略净值", "买入持有净值"):
        if col in out.columns:
            out[col] = out[col] / out[col].iloc[0]
    return out


def window_table(bt: dict, windows: list) -> pd.DataFrame:
    """多窗口对比表。windows: [(标签, 起始 Timestamp 或 None), ...]"""
    px = bt["price"]
    trades = bt["trades"]
    start0 = bt["window_start"]
    rows = []
    for label, start in windows:
        start = max(start or start0, start0)
        sub_px = px.loc[start:]
        sub_tr = [t for t in trades if t["entry_date"] >= sub_px.index[0]]
        if len(sub_px) < 30:
            continue
        r, eq, held = daily_equity(sub_px, sub_tr, cost_bps=0.0)
        d = daily_stats(r, eq, held, label)
        bh = buy_hold(sub_px)
        st = trade_stats(sub_tr, label)
        rows.append({
            "窗口": label,
            "起": sub_px.index[0].strftime("%Y-%m-%d"),
            "止": sub_px.index[-1].strftime("%Y-%m-%d"),
            "笔数": st.get("样本", 0),
            "胜率": st.get("胜率", np.nan),
            "单笔均值": st.get("均值", np.nan),
            "策略年化": d.get("年化", np.nan), "策略夏普": d.get("夏普", np.nan),
            "策略回撤": d.get("最大回撤", np.nan), "在场占比": d.get("在场占比", np.nan),
            "BH年化": bh.get("年化", np.nan), "BH夏普": bh.get("夏普", np.nan),
            "BH回撤": bh.get("最大回撤", np.nan),
        })
    return pd.DataFrame(rows)


# ============== 主入口 ==============
def build_backtest(df: pd.DataFrame, lookback_years: int = None, cost_bps_list=(0, 5, 10, 20)) -> dict:
    """一次算齐面板「回测表现」板块需要的全部数据。

    Args:
        df: 面板宽表（含 GC）
        lookback_years: 强度窗口，默认走 STRATEGY_PARAMS（回测口径 3 年）
        cost_bps_list: 成本敏感性扫描的单边 bp 列表
    """
    res = SG.calc_strategy(df, lookback_years=lookback_years)
    p = res["params"]
    sig = res["signals"]
    trades = res["trades"]
    price = df["GC"]
    px = price.dropna()

    # ---- 起点口径 ----
    env_ok = sig["env"].astype(str).ne("")
    first_valid = sig.index[env_ok][0] if env_ok.any() else px.index[0]
    sig_days = sig.index[sig["signal"].fillna(False)]
    first_signal = sig_days[0] if len(sig_days) else first_valid
    window_start = first_signal          # 实际活跃起点

    # ---- 逐日净值（活跃窗口） ----
    px_t = px.loc[window_start:]
    r0, eq0, held0 = daily_equity(px_t, trades, cost_bps=0.0)
    bh_r = px_t.pct_change().fillna(0.0)
    bh_eq = (1.0 + bh_r).cumprod()
    equity = pd.DataFrame({
        "GC": px_t,
        "策略日收益": r0,
        "策略净值": eq0,
        "买入持有净值": bh_eq,
        "持仓": held0,
        "策略回撤": eq0 / eq0.cummax() - 1.0,
        "买入持有回撤": bh_eq / bh_eq.cummax() - 1.0,
    })

    d0 = daily_stats(r0, eq0, held0, "策略")
    bh = buy_hold(px_t)

    # ---- 逐笔 ----
    closed = [t for t in trades if not t["still_open"]]
    t_all = trade_stats(trades, "全部")
    t_closed = trade_stats(closed, "已平仓")

    # ---- 出场原因 ----
    # 只统计已平仓：未平仓那笔没有出场原因（strategy 层给它的 reason 是占位「到期」，
    # 面板交易记录表会把 still_open 的行覆写成「持仓中」，这里必须同样排除，否则会被误记成到期）
    reason_rows = []
    for reason in ("止盈", "止损", "移动止损", "到期"):
        sub = [t for t in closed if t["reason"] == reason]
        if not sub:
            continue
        rets = np.array([t["ret"] for t in sub])
        reason_rows.append({
            "出场原因": reason, "笔数": len(sub),
            "占比": len(sub) / len(closed) if closed else np.nan,
            "单笔均值": float(rets.mean()),
            "平均持有天数": float(np.mean([t["hold"] for t in sub])),
        })
    reason_df = pd.DataFrame(reason_rows)

    # ---- 分支 ----
    branch_rows = []
    for b, lab in (("strong", "强环境 · 回调至 ~50"), ("weak", "弱环境 · 超跌至 ~20")):
        sub = [t for t in trades if t["branch"] == b]
        if not sub:
            continue
        st = trade_stats(sub, lab)
        branch_rows.append({
            "分支": lab, "笔数": st["样本"], "胜率": st["胜率"],
            "单笔均值": st["均值"], "盈亏比": st["盈亏比"],
            "平均持有天数": st["平均持有天数"],
            "平均盈利": st["平均胜"], "平均亏损": st["平均负"],
        })
    branch_df = pd.DataFrame(branch_rows)

    # ---- 成本敏感性 ----
    cost_rows = []
    for bps in cost_bps_list:
        rc, eqc, hc = daily_equity(px_t, trades, cost_bps=float(bps))
        dc = daily_stats(rc, eqc, hc, f"{bps}bp")
        cost_rows.append({
            "单边成本": f"{bps} bp", "年化": dc.get("年化", np.nan),
            "夏普": dc.get("夏普", np.nan), "最大回撤": dc.get("最大回撤", np.nan),
            "Calmar": dc.get("Calmar", np.nan),
        })
    cost_df = pd.DataFrame(cost_rows)

    # ---- 分年 ----
    yr_rows = []
    for y, grp in r0.groupby(r0.index.year):
        ret_y = float((1 + grp).cumprod().iloc[-1] - 1)
        bh_y = float((1 + bh_r.loc[grp.index]).prod() - 1)
        yr_rows.append({
            "年": int(y), "策略": ret_y, "买入持有": bh_y, "超额": ret_y - bh_y,
            "笔数": len([t for t in trades if t["entry_date"].year == y]),
            "在场占比": float(held0.loc[grp.index].mean()),
        })
    yearly = pd.DataFrame(yr_rows)

    # ---- 分窗口 ----
    end_dt = px.index[-1]
    windows = [
        ("全样本", window_start),
        ("近 20 年", end_dt - pd.DateOffset(years=20)),
        ("近 10 年", end_dt - pd.DateOffset(years=10)),
        ("近 5 年", end_dt - pd.DateOffset(years=5)),
    ]
    win_df = window_table(
        {"price": px, "trades": trades, "window_start": window_start}, windows)

    return {
        "params": p,
        "trades": trades,
        "signals": sig,
        "current": res["current"],
        "price": px,
        "first_valid": first_valid,
        "first_signal": first_signal,
        "window_start": window_start,
        "equity": equity,
        "summary": d0,
        "bh": bh,
        "trade_all": t_all,
        "trade_closed": t_closed,
        "reason": reason_df,
        "branch": branch_df,
        "cost": cost_df,
        "yearly": yearly,
        "windows": win_df,
    }
