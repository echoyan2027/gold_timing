"""v3.2 指标入口

v3.2 重大变更：
- 删除了 A/B/G 双框架打分（v3.0/v3.1）
- 改为调用 strength.py 计算 0-100 连续强度指数
- 保留 calc_all(df) 作为统一入口

返回值结构（向后兼容 + 扩展）：
{
    "strength": 0-100 Series,
    "components": 各指标 0-100 利多分位 dict,
    "weights": 各指标归一化权重 dict,
    "current": 最新一日状态,
}
"""
import pandas as pd

import gold_config as C
from strength import calc_strength, _strength_band


def calc_all(df: pd.DataFrame) -> dict:
    """统一入口：返回强度指数 + 各指标贡献"""
    return calc_strength(df)


# 兼容旧调用：返回 summary dict
def summary(result: dict) -> dict:
    """从强度指数结果提取简洁的 summary"""
    cur = result["current"]
    return {
        "score": cur["score"],
        "label": cur["band"]["label"],
        "action": cur["band"]["action"],
        "signal": cur["band"]["signal"],
        "color": cur["band"]["color"],
    }


if __name__ == "__main__":
    from data_loader import load_data
    df, _ = load_data(force_refresh=False)
    result = calc_all(df)
    cur = result["current"]

    print(f"日期: {cur['date']}")
    print(f"强度分: {cur['score']:.2f} / 100")
    print(f"档位: {cur['band']['label']}")
    print(f"行动: {cur['band']['action']}")
    print()
    print("指标贡献 Top 5:")
    contributions = sorted(
        [(name, cur['components'][name], result['weights'][name])
         for name in cur['components']],
        key=lambda x: x[1] * x[2],
        reverse=True,
    )
    for name, comp, weight in contributions[:5]:
        print(f"  {name:<25} 权重 {weight*100:>5.1f}%  分位 {comp:>5.1f}  贡献 {comp*weight:>5.2f}")