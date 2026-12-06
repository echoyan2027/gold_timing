"""数据加载：调用 data_auto.fetch_all() 拿 9 个核心指标"""
import pandas as pd
import numpy as np

import data_auto


def load_data(force_refresh: bool = False) -> tuple:
    """加载全部数据。

    Returns:
        (df_wide, status)
        - df_wide: 宽表 DataFrame，列名是短 key（US2Y/US10Y/.../GC/CU/WTI 等）
        - status: 缓存状态 dict
    """
    df = data_auto.fetch_all(force=force_refresh)
    # 全部指标 ffill（处理周末和美股节假日缺失）
    df = df.ffill()
    status = data_auto.get_update_status()
    return df, status


if __name__ == "__main__":
    df, status = load_data(force=True)
    print(f"shape: {df.shape}")
    print(f"列: {list(df.columns)}")
    print(f"时间: {df.index.min().date()} ~ {df.index.max().date()}")
    print(f"\n最新一日:")
    print(df.iloc[-1].to_string())
    print(f"\n状态: {status}")