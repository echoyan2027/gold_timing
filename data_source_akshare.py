"""宏观数据源：多源回退 + 单指标独立取数 + 失败沿用旧值

设计背景（2026-11-11 事故）：
    2026-11-11 刷新全面失败——
    - 恒生 connector 仍未从账号目录恢复（169 工具 / 3 provider）
    - akshare 走东财的接口（futures_global_hist_em / forex_hist_em）
      被对端掐断：ConnectionError RemoteDisconnected
      但同属东财的 futures_global_spot_em（实时）正常
      → 说明被限流的是 push2his 历史接口，不是整个东财
    - 之前的数据_auto 把所有指标打包成一次 fetch，任一指标挂掉就整批失败

核心改造：
    1. 每个指标独立取数，各自有「候选源链」（按优先级依次尝试）
    2. 某个指标全部候选源都失败 → 沿用缓存里的旧值，并标注为 stale
       （刷新不应该因为一个源挂了就整批回滚）
    3. 只有「一个指标都没拿到新数据」才算刷新失败
    4. provenance 记录每个指标的真实来源 / 最后真实观测日 / 失败原因

已知可用源（2026-11-11 实测）：
    新浪 全球期货日K   GC(纽约黄金) / HG(纽约铜) / CL(纽约原油)  → GC / CU / WTI
    新浪 美股日K      .INX                                      → SP500
    中债 美债收益率    bond_zh_us_rate()                         → US2Y/US10Y/US30Y
    东财（受限）      futures_global_hist_em / forex_hist_em     → 备用
"""
from pathlib import Path

import numpy as np
import pandas as pd
import requests

# ============== 常量 ==============
# ICE 美元指数公式：50.14348112 × Π(汇率^权重)
DXY_SCALE = 50.14348112
DXY_WEIGHTS = {
    "EURUSD": -0.576,
    "USDJPY": 0.136,
    "GBPUSD": -0.119,
    "USDCAD": 0.091,
    "USDSEK": 0.042,
    "USDCHF": 0.036,
}

# 恒生归档（TIPS10Y + akshare 起点之前的历史）
ARCHIVE_FILE = Path(__file__).parent / "data" / "auto" / "hengsheng_archive.csv"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
SINA_HEADERS = {"User-Agent": UA, "Referer": "https://finance.sina.com.cn"}
EM_HEADERS = {"User-Agent": UA, "Referer": "https://quote.eastmoney.com/"}

SINA_GLOBAL_FUTURES = (
    "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_=/"
    "GlobalFuturesService.getGlobalFuturesDailyKLine?symbol={}")
SINA_FX_DAILY = (
    "https://stock2.finance.sina.com.cn/forex/api/jsonp.php/var%20_=/"
    "NewForexService.getDayKLine?symbol={}")
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"
FRANKFURTER = "https://api.frankfurter.app/{start}..{end}?from=EUR&to={to}"


# ============== 工具 ==============
def _pick_close_col(df: pd.DataFrame) -> str:
    """东财/新浪历史表的收盘列名不统一，按优先级挑一个"""
    for kw in ("收盘", "最新价", "close", "Close"):
        hit = [c for c in df.columns if kw in str(c)]
        if hit:
            return hit[0]
    raise KeyError(f"找不到收盘列，现有列：{list(df.columns)}")


def _to_series(df: pd.DataFrame, date_col: str, value_col: str, name: str) -> pd.Series:
    s = df.set_index(date_col)[value_col].astype(float).sort_index()
    s.index = pd.to_datetime(s.index)
    s = s[~s.index.duplicated(keep="last")]
    s.name = name
    return s


def _retry(fn, tries: int = 3, delay: float = 1.5):
    """网络类瞬时故障重试（指数退避）"""
    import time
    last = None
    for i in range(tries):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            last = e
            if i < tries - 1:
                time.sleep(delay * (2 ** i))
    raise last


# ============== 源：新浪 全球期货日K（GC / HG / CL） ==============
def _sina_global_futures(symbol: str, name: str, scale: float = 1.0) -> pd.Series:
    """新浪外盘日K，返回收盘价序列

    实测 2026-11-11：GC/HG/CL 均可用
      - GC 起点 2016-11-11，HG 起点 2016-11-11，CL 起点 1996-11-11
      - HG 是**美分/磅**报价，scale=0.01 换算成美元/磅
    返回 JSON 数组：[{date, open, high, low, close, volume}, ...]
    """
    import json
    import re

    r = requests.get(SINA_GLOBAL_FUTURES.format(symbol), headers=SINA_HEADERS, timeout=30)
    m = re.search(r"var\s+_=\((\[.*\])\)\s*;?\s*$", r.text.strip(), re.S)
    if not m:
        raise ValueError(f"新浪期货 {symbol}: 响应无法解析 {r.text[:120]!r}")
    arr = json.loads(m.group(1))
    if not arr:
        raise ValueError(f"新浪期货 {symbol}: 返回空数组")
    rows = pd.DataFrame(arr)
    rows["date"] = pd.to_datetime(rows["date"])
    rows = rows.sort_values("date").drop_duplicates("date", keep="last")
    s = rows.set_index("date")["close"].astype(float) * scale
    s.name = name
    return s


# ============== 源：akshare 各接口 ==============
def _ak_em_futures(symbol: str, name: str) -> pd.Series:
    import akshare as ak

    df = _retry(lambda: ak.futures_global_hist_em(symbol=symbol))
    if df is None or len(df) == 0:
        raise ValueError(f"{name}: 东财返回空数据")
    return _to_series(df, "日期", _pick_close_col(df), name)


def _ak_sina_sp500() -> pd.Series:
    import akshare as ak

    df = _retry(lambda: ak.index_us_stock_sina(symbol=".INX"))
    if df is None or len(df) == 0:
        raise ValueError("SP500: 新浪返回空数据")
    return _to_series(df, "date", "close", "SP500")


# ============== 源：东财数据中心 中美国债收益率 ==============
# 实测 2026-11-11：
#   - 这个接口在 akshare 里叫 bond_zh_us_rate()，但它其实是**东财**数据中心的
#     （datacenter.eastmoney.com），不是中债 → 和 push2his 一样会被限流
#   - 接口硬上限 500 行/页，全量 19 页 = 9386 行
#   - 但 sr=-1 是按日期倒序，**第 1 页就是最近约 2 年** → 增量更新只需 1 个请求
#   - akshare 版本会把 19 页全拉一遍，对 2Y/10Y/30Y 各调一次 = 57 个请求 → 必被限流
EM_BOND_URL = "https://datacenter.eastmoney.com/api/data/get"
EM_BOND_PARAMS = {
    "type": "RPTA_WEB_TREASURYYIELD",
    "sty": "ALL",
    "st": "SOLAR_DATE",
    "sr": "-1",
    "token": "894050c76af8597a853f5b408b759f5d",
}
# 列名映射（akshare 的 rename 沿用同一套 EMM 编号）
# ⚠️ 这个接口同时含**中国**（EMM*）和**美国**（EMG*）两套收益率，别取错：
#   EMM00166466 = 中国 10Y（~1.6%）、EMG00001310 = 美国 10Y（~4%）
EM_BOND_COLS = {
    "EMG00001306": "US2Y",    # 美国国债收益率2年
    "EMG00001310": "US10Y",   # 美国国债收益率10年
    "EMG00001312": "US30Y",   # 美国国债收益率30年
}

_NEED_FROM = [None]   # 需要覆盖到的最早日期（由 set_need_from 设置）
_US_YIELD_CACHE = {}


def set_need_from(date):
    """告诉取数层需要覆盖到哪一天（决定翻几页）"""
    _NEED_FROM[0] = pd.Timestamp(date) if date is not None else None


def _em_us_yields(max_pages: int = 8) -> dict:
    """东财数据中心美债收益率：按需翻页（增量更新通常只要第 1 页）"""
    import time

    rows = []
    for page in range(1, max_pages + 1):
        params = dict(EM_BOND_PARAMS)
        params.update({"p": str(page), "ps": "500",
                       "pageNo": str(page), "pageNum": str(page)})
        r = _retry(lambda p=params: requests.get(EM_BOND_URL, params=p,
                                                  headers=EM_HEADERS, timeout=30))
        j = r.json()
        data = (j.get("result") or {}).get("data") or []
        if not data:
            break
        rows.extend(data)
        dates = [d.get("SOLAR_DATE") for d in data if d.get("SOLAR_DATE")]
        if not dates:
            break
        earliest = pd.Timestamp(min(dates))
        need = _NEED_FROM[0]
        if need is None or earliest <= need:
            break
        time.sleep(1.0)  # 页间限速

    if not rows:
        raise ValueError("东财美债收益率: 返回空数据")
    df = pd.DataFrame(rows)
    df["日期"] = pd.to_datetime(df["SOLAR_DATE"])
    df = df.sort_values("日期").drop_duplicates("日期", keep="last")
    out = {}
    for src, dst in EM_BOND_COLS.items():
        if src not in df.columns:
            continue
        s = df.set_index("日期")[src]
        s = pd.to_numeric(s, errors="coerce")
        s = s.dropna()
        s.name = dst
        out[dst] = s
    if not out:
        raise ValueError("东财美债收益率: 缺列 " + ",".join(EM_BOND_COLS))
    return out


def _ak_bond_zh_us_rate() -> dict:
    """备源：akshare bond_zh_us_rate()（全量 19 页，请求量大，仅在直连失败时用）"""
    import akshare as ak

    df = _retry(lambda: ak.bond_zh_us_rate(), tries=2, delay=3.0)
    if df is None or len(df) == 0:
        raise ValueError("美债收益率: 返回空数据")
    df["日期"] = pd.to_datetime(df["日期"])
    df = df.sort_values("日期")
    out = {}
    for src, dst in [("美国国债收益率2年", "US2Y"),
                     ("美国国债收益率10年", "US10Y"),
                     ("美国国债收益率30年", "US30Y")]:
        if src not in df.columns:
            raise KeyError(f"美债收益率: 缺列 {src}")
        s = df.set_index("日期")[src].astype(float)
        s = s[~s.index.duplicated(keep="last")]
        s.name = dst
        out[dst] = s
    return out


def _us_yield_bundle() -> dict:
    """三个期限共用一次请求（失败时缓存异常，避免重复打接口）"""
    if "bundle" in _US_YIELD_CACHE:
        v = _US_YIELD_CACHE["bundle"]
        if isinstance(v, Exception):
            raise v
        return v
    try:
        bundle = _em_us_yields()
    except Exception as e:
        try:
            bundle = _ak_bond_zh_us_rate()
        except Exception:
            _US_YIELD_CACHE["bundle"] = e
            raise e
    _US_YIELD_CACHE["bundle"] = bundle
    return bundle


def _ak_em_fx() -> dict:
    """东财外汇（备用 DXY 源）"""
    import akshare as ak

    parts = {}
    for sym in DXY_WEIGHTS:
        df = _retry(lambda s=sym: ak.forex_hist_em(symbol=s))
        if df is None or len(df) == 0:
            raise ValueError(f"东财外汇 {sym} 返回空数据")
        parts[sym] = _to_series(df, "日期", _pick_close_col(df), sym)
    return parts


# ============== 源：FRED（6 货币对 → DXY） ==============
# FRED 序列口径（均为 美元/单位外币）：
#   DEXUSEU = 每欧元美元数 → EURUSD = 1/DEXUSEU
#   DEXJPUS = 每美元日元数 → USDJPY = DEXJPUS
#   DEXUSUK = 每英镑美元数 → GBPUSD = 1/DEXUSUK
#   DEXCAUS = 每美元加元数 → USDCAD = DEXCAUS
#   DEXSDUS = 每美元瑞典克朗数 → USDSEK = DEXSDUS
#   DEXSZUS = 每美元瑞郎数   → USDCHF = DEXSZUS
FRED_FX_MAP = {
    "EURUSD": ("DEXUSEU", True),
    "USDJPY": ("DEXJPUS", False),
    "GBPUSD": ("DEXUSUK", True),
    "USDCAD": ("DEXCAUS", False),
    "USDSEK": ("DEXSDUS", False),
    "USDCHF": ("DEXSZUS", False),
}


def _fred_fx() -> dict:
    """FRED fredgraph.csv 取 6 个货币对"""
    import io

    out = {}
    for pair, (sid, invert) in FRED_FX_MAP.items():
        r = _retry(lambda s=sid: requests.get(FRED_CSV.format(s),
                                              headers={"User-Agent": UA}, timeout=30))
        if r.status_code != 200:
            raise ValueError(f"FRED {sid}: HTTP {r.status_code}")
        df = pd.read_csv(io.StringIO(r.text))
        if df.empty:
            raise ValueError(f"FRED {sid}: 空数据")
        df.columns = ["date", sid]
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df[sid] = pd.to_numeric(df[sid], errors="coerce")
        s = df.dropna().set_index("date")[sid].astype(float).sort_index()
        s.name = pair
        out[pair] = (1.0 / s) if invert else s
    return out


# ============== 源：frankfurter（ECB 汇率 → DXY） ==============
def _frankfurter_fx() -> dict:
    """ECB 参考汇率（EUR 基准）→ 6 个货币对

    注意：frankfurter 的 rates[day] 是"1 EUR = 多少外币"，所以
      USDJPY = rates.JPY / rates.USD   （不是 USD/JPY —— 写反会让 DXY 差 3.97 倍）
      GBPUSD = rates.USD / rates.GBP
    """
    start = (pd.Timestamp.today() - pd.Timedelta(days=365 * 12)).strftime("%Y-%m-%d")
    end = pd.Timestamp.today().strftime("%Y-%m-%d")
    url = FRANKFURTER.format(start=start, end=end,
                             to="USD,JPY,GBP,CAD,SEK,CHF")
    r = _retry(lambda: requests.get(url, timeout=30))
    j = r.json()
    rates = j.get("rates") or {}
    if not rates:
        raise ValueError("frankfurter: 空 rates")
    recs = []
    for day, kv in rates.items():
        rec = {"date": pd.Timestamp(day)}
        rec.update(kv)
        recs.append(rec)
    df = pd.DataFrame(recs).set_index("date").sort_index()
    out = {}
    for pair in DXY_WEIGHTS:
        if pair == "EURUSD":
            out[pair] = df["USD"].astype(float)
        elif pair == "USDJPY":
            out[pair] = (df["JPY"] / df["USD"]).astype(float)
        elif pair == "GBPUSD":
            out[pair] = (df["USD"] / df["GBP"]).astype(float)
        elif pair == "USDCAD":
            out[pair] = (df["CAD"] / df["USD"]).astype(float)
        elif pair == "USDSEK":
            out[pair] = (df["SEK"] / df["USD"]).astype(float)
        elif pair == "USDCHF":
            out[pair] = (df["CHF"] / df["USD"]).astype(float)
    return out


def _synth_dxy(pairs: dict) -> pd.Series:
    fx = pd.DataFrame(pairs).sort_index().ffill()
    log_sum = sum(DXY_WEIGHTS[k] * np.log(fx[k]) for k in DXY_WEIGHTS)
    dxy = (DXY_SCALE * np.exp(log_sum)).dropna()
    dxy.name = "DXY"
    return dxy


# ============== 候选源注册表 ==============
# 每个指标 → [(源名, 取数函数), ...]（按优先级）
def _gc():        return _sina_global_futures("GC", "GC")
def _cu():        return _sina_global_futures("HG", "CU", scale=0.01)  # 新浪 HG 是美分/磅
def _wti():       return _sina_global_futures("CL", "WTI")
def _sp500():     return _ak_sina_sp500()
def _us2y():      return _us_yield_bundle()["US2Y"]
def _us10y():     return _us_yield_bundle()["US10Y"]
def _us30y():     return _us_yield_bundle()["US30Y"]


def _dxy_em():
    return _synth_dxy(_ak_em_fx())


def _dxy_ff():
    return _synth_dxy(_frankfurter_fx())


# 东财 push2his 会被限流（实测：短时间内连续请求即 RemoteDisconnected，
# 静置若干分钟后恢复）。所以它只做备用源，且必须限速 + 快速失败。
_EM_LAST_CALL = [0.0]
_EM_MIN_INTERVAL = 8.0


def _em_throttle():
    import time
    dt = time.time() - _EM_LAST_CALL[0]
    if dt < _EM_MIN_INTERVAL:
        time.sleep(_EM_MIN_INTERVAL - dt)
    _EM_LAST_CALL[0] = time.time()


def _ak_em_futures_throttled(symbol: str, name: str) -> pd.Series:
    _em_throttle()
    return _ak_em_futures(symbol, name)


FETCHERS = {
    # 主源选「稳定不限流」的：新浪外盘日K（2026-11-11 实测可用）
    # 备源是东财（限流时会快速失败并跳过）
    "GC":    [("sina_futures", _gc), ("akshare_em", lambda: _ak_em_futures_throttled("GC00Y", "GC"))],
    "CU":    [("sina_futures", _cu), ("akshare_em", lambda: _ak_em_futures_throttled("HG00Y", "CU"))],
    "WTI":   [("sina_futures", _wti), ("akshare_em", lambda: _ak_em_futures_throttled("CL00Y", "WTI"))],
    "SP500": [("akshare_sina", _sp500)],
    "US2Y":  [("em_datacenter", _us2y), ("akshare_bond", _us2y)],
    "US10Y": [("em_datacenter", _us10y), ("akshare_bond", _us10y)],
    "US30Y": [("em_datacenter", _us30y), ("akshare_bond", _us30y)],
    # DXY：frankfurter(ECB) 为主（实测可用，与恒生近250日中位差 −0.008%）
    #      东财 forex 为备（限流时跳过）
    "DXY":   [("frankfurter", _dxy_ff), ("akshare_em_fx", _dxy_em)],
}

KEYS = list(FETCHERS.keys())


# ============== 主入口 ==============
def fetch_all(return_provenance: bool = False):
    """逐指标独立取数

    返回 (宽表, provenance, 失败明细)
    provenance[key] = {"source", "last_real", "ok": bool, "errors": [...]}
    """
    results, prov, failures = {}, {}, {}

    for key, candidates in FETCHERS.items():
        errs = []
        ok = False
        for src_name, fn in candidates:
            try:
                s = fn()
                if s is None or len(s.dropna()) == 0:
                    raise ValueError(f"{src_name}: 返回空数据")
                s = s.copy()
                s.name = key
                results[key] = s
                real = s.dropna()
                prov[key] = {
                    "source": src_name,
                    "last_real": str(real.index[-1].date()) if len(real) else None,
                    "ok": True,
                    "errors": errs,
                }
                ok = True
                break
            except Exception as e:  # noqa: BLE001
                errs.append(f"{src_name}: {type(e).__name__}: {str(e)[:120]}")
        if not ok:
            prov[key] = {"source": None, "last_real": None, "ok": False, "errors": errs}
            failures[key] = " | ".join(errs)

    if not results:
        raise RuntimeError("所有指标的候选源均失败：" +
                           " ;; ".join(f"{k}: {v}" for k, v in failures.items()))

    df = pd.DataFrame(results).sort_index()
    df = df[~df.index.duplicated(keep="last")]
    df = df.ffill()
    if return_provenance:
        return df, prov, failures
    return df


def merge_with_base(df_new: pd.DataFrame, base: pd.DataFrame = None,
                    provenance: dict = None) -> pd.DataFrame:
    """新数据 + 已有基线合并：**只补基线末日之后的新增日期**

    为什么不做"新源覆盖重叠段"（2026-11-11 实测）：
      - 新浪 GC/HG 起点 2016-11-11，frankfurter 起点 2014-11-14
      - 覆盖拼接处会出现台阶：GC −2.07%、CU −1.32%、DXY +11.41%
      - 而新源与「当前缓存（同为东财口径）」近 250 日一致性是 −0.005% ~ −0.016%
      → 结论：历史全部保留旧值，新源只负责增量，接缝差异≈0%

    base 优先用当前缓存（已含恒生归档的 1970 起完整历史），
    缓存缺失时退回恒生归档。
    """
    if base is None:
        base = load_archive()
    if base is None or base.empty:
        return df_new

    base = base.sort_index()
    cut = base.index.max()
    merged = base.copy()

    extra = df_new.loc[df_new.index > cut]
    if not extra.empty:
        # ⚠️ 必须先扩展 DataFrame 索引：给已有列赋更长的 Series 时，
        #    pandas 会按 DataFrame 原索引对齐 → 新增日期被静默丢弃
        new_index = merged.index.union(extra.index).sort_values()
        merged = merged.reindex(new_index)
        for col in extra.columns:
            add = extra[col].reindex(new_index)
            if col in merged.columns:
                merged[col] = merged[col].fillna(add)
            else:
                merged[col] = add

    # TIPS10Y：任何源都拿不到，保留基线里的归档值不动
    if "TIPS10Y" not in df_new.columns and "TIPS10Y" in merged.columns:
        if provenance is not None and "TIPS10Y" not in provenance:
            # ⚠️ merged 里的 TIPS10Y 已被 ffill 到末日，last_real 必须取**归档原始值**
            #    的最后一个非空日，否则会把延续值误报成 11-11 的新数据
            real = merged["TIPS10Y"].dropna()
            arch = load_archive()
            if "TIPS10Y" in arch.columns:
                raw = arch["TIPS10Y"].dropna()
                if len(raw):
                    real = raw
            provenance["TIPS10Y"] = {
                "source": "hengsheng_archive",
                "last_real": str(real.index[-1].date()) if len(real) else None,
                "ok": True,
                "errors": [],
                "carried": True,
            }

    merged = merged.sort_index()
    merged = merged[~merged.index.duplicated(keep="last")]
    # 各源交易日历不同 → 合并后有稀疏日期，统一前值填充（与原恒生管道一致）
    merged = merged.ffill()
    return merged


def load_archive() -> pd.DataFrame:
    """读恒生长历史归档（不存在则返回空表）"""
    if not ARCHIVE_FILE.exists():
        return pd.DataFrame()
    try:
        df = pd.read_csv(ARCHIVE_FILE, index_col=0, parse_dates=True)
        return df.sort_index()
    except Exception:
        return pd.DataFrame()


def ensure_archive(source_hint: Path = None) -> bool:
    """确保归档文件存在（从 research/data/wide_long.csv 复制过来）"""
    if ARCHIVE_FILE.exists():
        return True
    candidates = [source_hint] if source_hint else []
    candidates += [
        Path(__file__).parent / "research" / "data" / "wide_long.csv",
        Path(__file__).parent.parent / "research" / "data" / "wide_long.csv",
    ]
    for c in candidates:
        if c and Path(c).exists():
            ARCHIVE_FILE.parent.mkdir(parents=True, exist_ok=True)
            import shutil
            shutil.copy2(str(c), str(ARCHIVE_FILE))
            return True
    return False
