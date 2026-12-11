# -*- coding: utf-8 -*-
"""strategy.py · 双指数交易规则（面板执行层）

规则出处：research/step10~13 回测结论
         （docs/双指数交易策略回测报告_2026-11.md）

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
规则全文（面板固定文案与本模块计算口径完全一致）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
环境判定（基本面强度指数 S，3 年滚动分位）：
    强环境：S > 50
    弱环境：S < 50
    （S 需 7/7 个指标齐备，否则该日无环境判定）

触发条件（短线择时指数 T）：
    回落：T(t) < T(t−3)（3 个交易日内走低）
    接近强环境买点：|T − 50| ≤ 10
    接近弱环境买点：|T − 20| ≤ 10

入场：
    强环境 + 回落 + T 落在 40~60  → 信号日收盘出信号，次日收盘买入
    弱环境 + 回落 + T 落在 10~30  → 信号日收盘出信号，次日收盘买入

出场：
    不设固定止盈（v3.12 起取消 +5% 止盈）
    止损：入场价 −5%
    移动止损：浮盈达到 +2% 后，止损线每日上移到「当日收盘价 ×(1−2%)」，只上移不下移
    持有上限：60 个交易日，到期按当日收盘价平仓
    持仓期间不重复建仓（非重叠）

移动止损的出处：research/step18_structural.py 与 step19_trail_validate.py
    · 细网格 30 组里 17 组「胜率/年化/夏普/回撤」四项同时优于无移动止损的旧规则
    · 胜率差 +11.7pp，bootstrap CI [+1.2pp, +22.3pp] 不含 0
    · 固定参数样本外（1995-2026）年化 6.19% / 夏普 0.752 / 回撤 −18.6%，旧规则 5.68% / 0.661 / −25.2%
    · 与「调出场参数」不同：step17 证明调参数前推跑不赢旧规则，改结构则稳定跑赢

取消固定止盈的出处：research/step27~step32（2026-12-11 实测）
    · 诊断：强环境 109 笔离场后 40 日金价仍涨 2.24%，止盈离场的 50 笔之后 60 日再涨 3.63%
      → +5% 固定止盈在砍右尾，而不是在控风险（风险由 −5% 止损与移动止损承担）
    · 排除「暴露漂移」：只放宽持有上限（+0.43pp）、只放宽跟踪回撤（−1.92pp）、
      只放宽止损（−1.29pp）全部变差，只有取消止盈单调变好
    · 排除「只在牛市有效」：剔除买入持有年化 >15% 的年份后年化 1.17% → 2.39%，回撤更小
    · 排除「变相持有」：相对买入持有的年化 α 4.22% → 7.44%，BH 暴露 β 仅 0.31 → 0.39
    · 严格前推（训练期选规则 → 测试期检验）样本外年化 8.39% → 12.54%，
      回撤 −18.60% → −17.24%，Bootstrap 年化差 95% CI [+1.88%, +6.59%]，P(>0)=100%
    · 全样本口径：年化 8.48% → 14.30%，夏普 0.936 → 1.391，回撤 −18.60% → −18.55%，
      胜率 80.47% → 80.31%（不变），盈亏比 2.88 → 4.19，在场 37.6% → 45.0%
    · 同期验证：环境再细分（S 分档 / S 动量分档）反而更差，比「强环境统一放宽」低 1.62pp
      → 环境二分够用，分层无收益

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
与回测的一致性
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
本模块的 make_signals / _simulate 与 research/step10_strategy.py 同源同参数，
历史交易序列应逐笔一致（可用 tests 脚本核对）。若修改参数，两边必须同步。

价格基准：GC（COMEX 黄金期货主力，美元/盎司）——与回测同一序列。
实际下单标的（518880 黄金 ETF）会有跟踪误差与汇率因素，规则本身不因此改变。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strength import calc_strength
from timing import calc_timing


# ============== 规则参数（唯一来源） ==============
STRATEGY_PARAMS = dict(
    lookback_years=3,        # 强度指数滚动分位窗口（回测口径，v3.10 由 5 年改为 3 年）
    target_strong=50.0,      # 强环境目标择时分
    target_weak=20.0,        # 弱环境目标择时分
    band=10.0,               # "接近"带宽（两侧对称）
    decline_k=3,             # 回落判定回看交易日数
    entry_delay=1,           # 信号日 → 次日收盘成交
    take_profit=None,         # 不设固定止盈（v3.12 起取消；None = 不触发止盈出场）
    stop_loss=-0.05,         # 止损 −5%
    trail_trigger=0.02,      # 移动止损触发线：浮盈达到 +2%
    trail_pct=0.02,          # 移动止损回撤：止损上移到「收盘价 ×(1−2%)」
    max_hold=60,             # 持有上限 60 个交易日
    min_valid_dims=7,        # 强度指数有效门槛（v3.11 由 5 改为 7：要求 7/7 成分齐备）
)

BRANCH_LABEL = {
    "strong": "强环境 · 回调至 ~50",
    "weak": "弱环境 · 超跌至 ~20",
}
ENV_LABEL = {"strong": "强环境", "weak": "弱环境"}


# ============== 信号计算 ==============
def make_signals(S: pd.Series, T: pd.Series, nvalid: pd.Series,
                 p: dict = None) -> dict:
    """生成各分支信号序列（与 step10_strategy.make_signals 同口径）

    Returns: dict，键为 'strong' / 'weak' / 'all'，值为 bool Series
    """
    p = p or STRATEGY_PARAMS
    ok = nvalid >= p["min_valid_dims"]
    S_ = S.where(ok)
    falling = T < T.shift(p["decline_k"])
    ts, tw = p["target_strong"], p["target_weak"]
    near_s = (T - ts).abs() <= p["band"]
    near_w = (T - tw).abs() <= p["band"]
    out = {
        "strong": (S_ > 50) & falling & near_s,
        "weak": (S_ < 50) & falling & near_w,
    }
    out["all"] = out["strong"] | out["weak"]
    return out


def _simulate(price: pd.Series, signals: pd.Series, p: dict) -> list:
    """非重叠逐笔模拟（收盘价触价即成交），与 step10_strategy.simulate 同口径

    与回测版的差异：
      · 额外返回 still_open 标记，用于识别"数据边界处尚未真正平仓"的持仓
        （到期日还没到的最后一笔）
      · 支持移动止损（p["trail_trigger"] / p["trail_pct"]，缺省或 None 表示关闭）
      · 支持关闭固定止盈（p["take_profit"] 为 None 表示不设止盈线，v3.12 起的默认口径）
    """
    px = price.dropna()
    sig = signals.reindex(px.index).fillna(False).to_numpy(bool)
    vals = px.to_numpy(float)
    dates = px.index
    n = len(px)
    pos = np.flatnonzero(sig)
    tp, sl = p.get("take_profit"), p["stop_loss"]
    max_hold, entry_delay = p["max_hold"], p["entry_delay"]
    trail_at, trail_pct = p.get("trail_trigger"), p.get("trail_pct")

    trades = []
    ptr = 0
    while ptr < len(pos):
        i = pos[ptr]
        ei = i + entry_delay
        if ei >= n:
            break
        entry = vals[ei]
        tp_px = entry * (1 + tp) if tp is not None else None   # None = 不设固定止盈
        sl_px = entry * (1 + sl)
        cur_sl, trailed = sl_px, False
        exit_i = reason = exit_px = None
        last_j = min(ei + max_hold, n - 1)
        for j in range(ei, last_j + 1):
            pj = vals[j]
            # 移动止损：浮盈达触发线后，止损上移到「收盘价 ×(1−回撤)」，只上移不下移
            if trail_at is not None and trail_pct is not None and pj >= entry * (1 + trail_at):
                cand = pj * (1 - trail_pct)
                if cand > cur_sl:
                    cur_sl, trailed = cand, True
            if pj <= cur_sl:
                exit_i, exit_px = j, cur_sl
                reason = "移动止损" if trailed else "止损"
                break
            if tp_px is not None and pj >= tp_px:
                exit_i, reason, exit_px = j, "止盈", tp_px
                break
        if exit_i is None:
            exit_i, reason, exit_px = last_j, "到期", vals[last_j]
        # 到期日还没到（被数据末尾截断）→ 视为仍持仓
        still_open = (reason == "到期") and (ei + max_hold > n - 1)
        trades.append({
            "signal_date": dates[i],
            "entry_date": dates[ei],
            "entry_px": entry,
            "exit_date": dates[exit_i],
            "exit_px": exit_px,
            "ret": exit_px / entry - 1.0,
            "hold": exit_i - ei + 1,
            "reason": reason,
            "still_open": bool(still_open),
        })
        # 非重叠：持仓/到期之后才找下一笔
        ptr = int(np.searchsorted(pos, exit_i + 1, side="left"))
    return trades


def _branch_of(row) -> str:
    return "strong" if row["strong"] else "weak"


def calc_strategy(df: pd.DataFrame, lookback_years: int = None) -> dict:
    """计算交易规则的全部执行态信息

    Args:
        df: 面板宽表（含 GC 列）
        lookback_years: 强度指数滚动分位窗口，默认 3（回测口径）

    Returns:
        {
          "params": {...},
          "signals": DataFrame(date, S, T, env, falling, near, branch, signal),
          "trades": list[dict],          # 完整非重叠交易序列
          "recent_trades": list[dict],   # 最近 N 笔
          "current": {...},              # 当前执行状态
          "stats": {...},                # 少量汇总（笔数/胜率/均值）
        }
    """
    p = dict(STRATEGY_PARAMS)
    if lookback_years is not None:
        p["lookback_years"] = lookback_years

    df = df.sort_index()
    sres = calc_strength(df, lookback_years=p["lookback_years"])
    tres = calc_timing(df)
    S = sres["index"]
    T = tres["index"]
    comp = pd.DataFrame(sres["components"])
    nvalid = comp.notna().sum(axis=1) if len(comp.columns) else pd.Series(0, index=df.index)

    sig = make_signals(S, T, nvalid, p)
    price = df["GC"]

    # ---------- 信号明细表 ----------
    env = pd.Series(np.where(S.where(nvalid >= p["min_valid_dims"]) > 50, "strong",
                             np.where(S.where(nvalid >= p["min_valid_dims"]) < 50, "weak", "")),
                    index=df.index, dtype=object)
    falling = T < T.shift(p["decline_k"])
    near_s = (T - p["target_strong"]).abs() <= p["band"]
    near_w = (T - p["target_weak"]).abs() <= p["band"]
    near = pd.Series(np.where(sig["strong"], True,
                              np.where(sig["weak"], True, False)), index=df.index)
    branch = pd.Series(np.where(sig["strong"], "strong",
                                np.where(sig["weak"], "weak", "")), index=df.index, dtype=object)
    signals = pd.DataFrame({
        "S": S, "T": T, "env": env, "falling": falling, "near": near,
        "branch": branch, "signal": sig["all"],
    })

    # ---------- 交易序列（非重叠） ----------
    trades = _simulate(price, sig["all"], p)
    # 给每笔补上触发分支与环境
    for t in trades:
        sd = t["signal_date"]
        b = branch.get(sd, "") if sd in branch.index else ""
        t["branch"] = b
        t["env"] = env.get(sd, "") if sd in env.index else ""
        t["branch_label"] = BRANCH_LABEL.get(b, "—")
        t["env_label"] = ENV_LABEL.get(t["env"], "—")
        t["status"] = "持仓中" if t["still_open"] else "已平仓"
        t["strength_at_signal"] = float(S.loc[sd]) if sd in S.index and pd.notna(S.loc[sd]) else np.nan
        t["timing_at_signal"] = float(T.loc[sd]) if sd in T.index and pd.notna(T.loc[sd]) else np.nan

    last_date = df.index[-1]
    last_px = float(price.dropna().iloc[-1])

    # ---------- 当前持仓 ----------
    open_pos = None
    if trades and trades[-1]["still_open"]:
        t = trades[-1]
        entry_px = t["entry_px"]
        _tp = p.get("take_profit")
        tp_px = entry_px * (1 + _tp) if _tp is not None else None   # None = 不设固定止盈
        sl_px = entry_px * (1 + p["stop_loss"])
        held = len(price.loc[t["entry_date"]:last_date]) - 1

        # 当前有效止损线：按持仓期逐日重放移动止损（口径与 _simulate 完全一致）
        cur_sl, trail_active = sl_px, False
        _ta, _tpct = p.get("trail_trigger"), p.get("trail_pct")
        if _ta is not None and _tpct is not None:
            for _pj in price.loc[t["entry_date"]:last_date].dropna().to_numpy(float):
                if _pj >= entry_px * (1 + _ta):
                    _cand = _pj * (1 - _tpct)
                    if _cand > cur_sl:
                        cur_sl, trail_active = _cand, True

        open_pos = {
            "signal_date": t["signal_date"],
            "entry_date": t["entry_date"],
            "entry_px": entry_px,
            "current_px": last_px,
            "pnl": last_px / entry_px - 1.0,
            "tp_px": tp_px,              # 固定止盈价（None = 不设固定止盈）
            "sl_px": cur_sl,              # 当前有效止损线（含移动止损上移）
            "sl_px_initial": sl_px,       # 初始止损线
            "trail_active": trail_active, # 移动止损是否已生效
            "to_tp": (tp_px - last_px) if tp_px is not None else None,
            "to_tp_pct": (tp_px / last_px - 1.0) if tp_px is not None else None,
            "to_sl": last_px - cur_sl,
            "to_sl_pct": cur_sl / last_px - 1.0,
            "held_days": held,
            "max_hold": p["max_hold"],
            "days_left": max(p["max_hold"] - held, 0),
            "branch_label": t["branch_label"],
            "env_label": t["env_label"],
            "strength_at_signal": t["strength_at_signal"],
            "timing_at_signal": t["timing_at_signal"],
        }

    # ---------- 当前信号状态 ----------
    today_signal = bool(sig["all"].iloc[-1]) if len(sig["all"]) else False
    today_branch = branch.iloc[-1] if len(branch) else ""
    today_env = env.iloc[-1] if len(env) else ""
    s_now = float(S.iloc[-1]) if pd.notna(S.iloc[-1]) else None
    t_now = float(T.iloc[-1]) if pd.notna(T.iloc[-1]) else None

    if open_pos is not None:
        status = "持仓中"
        status_detail = (f"自 {open_pos['entry_date'].date()} 建仓，浮盈 {open_pos['pnl']*100:+.2f}%"
                         f"（{open_pos['branch_label']}）")
    elif today_signal:
        status = "信号中"
        status_detail = (f"今日触发「{BRANCH_LABEL.get(today_branch, '—')}」，"
                         f"按规则次日收盘建仓")
    else:
        status = "空仓观望"
        status_detail = "当前无入场条件满足"

    # 持仓中但今日又出信号 → 提示但不重复建仓
    skipped = bool(open_pos is not None and today_signal)

    # 最近一次出信号（不论是否建仓）
    all_sig = sig["all"].fillna(False)
    sig_days = all_sig[all_sig].index
    last_signal_date = sig_days[-1] if len(sig_days) else None
    taken_sig_dates = {t["signal_date"] for t in trades}
    last_signal_skipped = bool(
        last_signal_date is not None and last_signal_date not in taken_sig_dates)

    current = {
        "date": last_date.date(),
        "strength": s_now,
        "timing": t_now,
        "env": today_env,
        "env_label": ENV_LABEL.get(today_env, "—"),
        "signal_today": today_signal,
        "branch": today_branch,
        "branch_label": BRANCH_LABEL.get(today_branch, "—"),
        "falling": bool(falling.iloc[-1]) if len(falling) else False,
        "near": bool(near.iloc[-1]) if len(near) else False,
        "status": status,
        "status_detail": status_detail,
        "position": open_pos,
        "skipped_due_to_position": skipped,
        "last_signal_date": last_signal_date.date() if last_signal_date is not None else None,
        "last_signal_skipped": last_signal_skipped,
    }

    # ---------- 汇总（仅必要字段） ----------
    closed = [t for t in trades if not t["still_open"]]
    rets = np.array([t["ret"] for t in closed]) if closed else np.array([])
    stats = {
        "总笔数": len(trades),
        "已平仓": len(closed),
        "胜率": float((rets > 0).mean()) if len(rets) else None,
        "单笔均值": float(rets.mean()) if len(rets) else None,
    }

    return {
        "params": p,
        "signals": signals,
        "trades": trades,
        "recent_trades": trades[-10:][::-1],
        "current": current,
        "stats": stats,
    }


# ============== 规则文案（面板固定展示） ==============
RULE_TEXT = {
    "入场": [
        "强环境（强度指数 3 年分位 > 50）：择时指数回落到 40~60，且比 3 个交易日前更低 → 次日收盘买入",
        "弱环境（强度指数 3 年分位 < 50）：择时指数回落到 10~30，且比 3 个交易日前更低 → 次日收盘买入",
    ],
    "出场": [
        "不设固定止盈（取消 +5% 止盈，让主升浪走完，退出只由止损 / 移动止损 / 持有上限决定）",
        "止损：入场价 −5%",
        "移动止损：浮盈达到 +2% 后，止损线每日上移到「当日收盘价 ×(1−2%)」，只上移不下移",
        "持有上限：60 个交易日，到期按当日收盘价平仓",
        "持仓期间不重复建仓",
    ],
    "纪律": [
        "规则写死后不临时改动",
        "不加杠杆",
        "每季度复盘最近 20 笔，胜率低于 45% 或连亏 8 笔则暂停",
    ],
}


if __name__ == "__main__":
    from data_loader import load_data

    df, _ = load_data(force_refresh=False)
    r = calc_strategy(df)
    c = r["current"]
    print("=" * 70)
    print("交易规则执行状态")
    print("=" * 70)
    print(f"日期        {c['date']}")
    print(f"强度分 S    {c['strength']:.2f}  ({c['env_label']})")
    print(f"择时分 T    {c['timing']:.2f}")
    print(f"回落? {c['falling']}   接近? {c['near']}")
    print(f"状态        {c['status']}  —  {c['status_detail']}")
    if c["position"]:
        pos = c["position"]
        print(f"\n持仓：{pos['entry_date'].date()} @ {pos['entry_px']:.2f}"
              f" → 现价 {pos['current_px']:.2f}  浮盈 {pos['pnl']*100:+.2f}%")
        print(f"  距止损 {pos['to_sl']:.2f}（{pos['to_sl_pct']*100:+.2f}%）"
              + (f"  距止盈 {pos['to_tp']:.2f}（{pos['to_tp_pct']*100:+.2f}%）"
                 if pos.get("to_tp") is not None else "  不设固定止盈"))
        print(f"  已持有 {pos['held_days']} 天，剩余 {pos['days_left']} 天")
    print(f"\n交易笔数 {r['stats']['总笔数']}  已平仓 {r['stats']['已平仓']}  "
          f"胜率 {r['stats']['胜率']*100:.1f}%" if r["stats"]["胜率"] else "")
    print("\n最近 10 笔：")
    for t in r["recent_trades"]:
        print(f"  {str(t['signal_date'].date())} {t['branch_label']:<18s} "
              f"入 {t['entry_px']:.2f} → 出 {t['exit_px']:.2f} "
              f"{t['ret']*100:+6.2f}%  {t['reason']}")
