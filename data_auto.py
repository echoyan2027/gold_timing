"""自动拉数据：多源回退（恒生 connector → akshare → 本地缓存）

数据源策略（2026-11-03 起）：
- 恒生金融数据库（mcode-tools connector）—— 首选，但 2026-11 起该 connector
  已从账号的 connector 目录中消失，此时自动降级到 akshare
- akshare（东财 + 新浪 + 中债）—— 备用源，9 个指标全可覆盖
  （DXY 由 6 货币篮子按 ICE 公式合成，TIPS10Y 由恒生归档回填）
- 本地缓存 —— 最后的兜底，**且失败会显式记录到 meta.json，不再静默吞掉**

数据更新策略：
- 本地缓存 < 24 小时就跳过
- 否则依次尝试各数据源
- 全部失败时用本地缓存兜底，并把错误原因写进 meta.json 供 UI 展示
"""
import json
import subprocess
import pandas as pd
import requests
from pathlib import Path
from datetime import datetime, timedelta
import tempfile

CACHE_DIR = Path(__file__).parent / "data" / "auto"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# 9 个核心指标 + 恒生数据库指标 ID
# 数据从 2013-01-01 开始拉，覆盖 13 年
INDICATORS = [
    # A 维度：实际利率与利差
    {"id": "500132345", "key": "US2Y",  "name": "国债收益率:2年:美国:当期值:周", "alias": "美债2Y",   "unit": "%"},
    {"id": "500131508", "key": "US10Y", "name": "国债收益率:10年:美国:日",         "alias": "美债10Y",  "unit": "%"},
    {"id": "500132351", "key": "US30Y", "name": "国债收益率:30年:美国:当期值:周", "alias": "美债30Y",  "unit": "%"},
    {"id": "500166735", "key": "TIPS10Y","name": "通胀保值债券收益率(TIPS):10年:美国:当期值:周", "alias": "10Y TIPS", "unit": "%"},
    # B 维度：美元
    {"id": "500176926", "key": "DXY",    "name": "美元指数收盘价:美国:日",         "alias": "DXY",      "unit": "点"},
    # G 维度：跨资产核心
    {"id": "1330021181", "key": "GC",     "name": "COMEX:期货收盘价(连续):黄金:日", "alias": "COMEX黄金", "unit": "美元/盎司"},
    {"id": "500131506", "key": "SP500",  "name": "标准普尔500指数:美国:日",        "alias": "SP500",    "unit": ""},
    {"id": "1330021180", "key": "CU",     "name": "COMEX:期货收盘价(连续):铜:日",   "alias": "COMEX铜",  "unit": "美元/磅"},
    {"id": "1380161299", "key": "WTI",    "name": "参考价:WTI原油:日",              "alias": "WTI原油",  "unit": "美元/桶"},
]

CACHE_FILE = CACHE_DIR / "all_indicators.csv"
META_FILE = CACHE_DIR / "meta.json"
CACHE_MAX_AGE_HOURS = 24

KEYS = [ind["key"] for ind in INDICATORS]


# ============== 状态记录（供 UI 展示失败原因） ==============
def _write_meta(**kwargs):
    """写 meta.json

    ⚠️ 显式传 None 即表示「清除该字段」（如 last_error=None）
    —— 不能用 "if v is not None" 过滤，否则成功后旧错误永远清不掉
    """
    meta = {}
    if META_FILE.exists():
        try:
            meta = json.loads(META_FILE.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    meta.update(kwargs)
    try:
        META_FILE.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    return meta


def _read_meta() -> dict:
    if not META_FILE.exists():
        return {}
    try:
        return json.loads(META_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _cache_age_hours(path: Path) -> float:
    if not path.exists():
        return float("inf")
    mtime = datetime.fromtimestamp(path.stat().st_mtime)
    return (datetime.now() - mtime).total_seconds() / 3600


# ============== 源 1：恒生金融数据库 ==============
def _resolve_mcode_tools() -> str:
    """定位 mcode-tools 可执行文件（绝对路径），避免依赖进程 PATH

    实测坑（2026-11-11）：看门狗/计划任务拉起的 streamlit 进程 PATH 里
    没有 C:\\Users\\001\\.minimax\\bin，shell=True 调 "mcode-tools" 直接报
    「'mcode-tools' 不是内部或外部命令」。改为绝对路径调用后稳定。
    """
    import shutil
    exe = shutil.which("mcode-tools")
    if exe and Path(exe).exists():
        return exe
    for cand in (Path.home() / ".minimax" / "bin" / "mcode-tools.cmd",
                 Path(r"C:\Users\001\.minimax\bin\mcode-tools.cmd")):
        if cand.exists():
            return str(cand)
    raise FileNotFoundError(
        "找不到 mcode-tools 可执行文件（PATH 与 %USERPROFILE%\\.minimax\\bin 均未命中）")


def _call_hengsheng_fetch_macro(indic_ids: list, begin_date: str, end_date: str) -> str:
    """调用 mcode-tools fetch_macro，返回 CSV 下载 URL"""
    payload = {
        "indic_ids": indic_ids,
        "begin_date": begin_date,
        "end_date": end_date,
    }
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
        args_path = f.name
    exe = _resolve_mcode_tools()
    try:
        # 用绝对路径 + shell=False：绕开 cmd.exe 的 PATH 查找
        # encoding="utf-8" errors="replace"：mcode-tools 输出可能含非 UTF-8 字节，
        # 默认 GBK 解码会崩溃导致 _readerthread 异常、stdout 变 None
        result = subprocess.run(
            [exe, "connector", "call", "connector__hengsheng__fetch_macro",
             "--args-file", args_path],
            capture_output=True, text=True, timeout=180, shell=False,
            encoding="utf-8", errors="replace",
        )
        if result.returncode != 0:
            raise RuntimeError(f"mcode-tools 调用失败 (returncode={result.returncode}): {result.stderr[:500]}")
        # 兜底：stdout 为 None 或空（mcode-tools 异常退出 / token 过期 / 网络问题）
        if result.stdout is None or not result.stdout.strip():
            stderr_msg = (result.stderr or "")[:500]
            raise RuntimeError(
                f"mcode-tools 返回空 stdout（可能 token 过期 / 服务异常）。"
                f"returncode={result.returncode}, stderr={stderr_msg}"
            )
        # 解析返回的 JSON（包在 [{"type":"text","text":"{...}"}] 里）
        outer = json.loads(result.stdout)
        if not outer or not isinstance(outer, list) or "text" not in outer[0]:
            raise RuntimeError(f"mcode-tools 返回结构异常：{str(outer)[:300]}")
        inner = json.loads(outer[0]["text"])
        if "download" not in inner or "url" not in inner["download"]:
            raise RuntimeError(f"mcode-tools 返回无 download.url：{str(inner)[:300]}")
        return inner["download"]["url"]
    finally:
        Path(args_path).unlink(missing_ok=True)


def _download_csv(url: str) -> pd.DataFrame:
    """从 OSS 下载 CSV"""
    resp = requests.get(url, timeout=60)
    resp.raise_for_status()
    from io import StringIO
    return pd.read_csv(StringIO(resp.text))


def _fetch_hengsheng() -> tuple[pd.DataFrame, dict]:
    """源 1：恒生金融数据库"""
    ids = [ind["id"] for ind in INDICATORS]
    end_date = datetime.now().strftime("%Y-%m-%d")
    begin_date = "2013-01-01"

    csv_url = _call_hengsheng_fetch_macro(ids, begin_date, end_date)
    df_raw = _download_csv(csv_url)

    df_wide = df_raw.pivot_table(
        index="指标日期",
        columns="指标名称",
        values="指标数值",
        aggfunc="first",
    )
    df_wide.index = pd.to_datetime(df_wide.index)
    df_wide = df_wide.sort_index()

    name_to_key = {ind["name"]: ind["key"] for ind in INDICATORS}
    df_wide = df_wide.rename(columns=name_to_key)

    prov = {}
    for k in df_wide.columns:
        real = df_wide[k].dropna()
        prov[k] = {"source": "hengsheng", "last_real": str(real.index[-1].date()) if len(real) else None}

    # 周度数据 ffill（2Y / 30Y / TIPS）：用最近一周的值填充当周其他日
    for k in ("US2Y", "US30Y", "TIPS10Y"):
        if k in df_wide.columns:
            df_wide[k] = df_wide[k].ffill()
    return df_wide, prov


# ============== 源 2：akshare ==============
def _fetch_akshare() -> tuple[pd.DataFrame, dict, dict]:
    """源 2：akshare + 新浪 + 中债 + ECB（逐指标独立取数）

    base = 当前缓存（含恒生归档的 1970 起完整历史）
    新源只补 base 末日之后的增量 → 历史序列一动不动，接缝差异≈0
    """
    import data_source_akshare as aks
    aks.ensure_archive()
    base = _load_cache() if CACHE_FILE.exists() else aks.load_archive()
    # 告诉取数层需要覆盖到哪一天（决定翻几页，避免打爆接口被限流）
    if base is not None and len(base.index):
        aks.set_need_from(base.index.max())
    raw, prov, failures = aks.fetch_all(return_provenance=True)
    merged = aks.merge_with_base(raw, base, provenance=prov)
    return merged, prov, failures


# ============== 主入口 ==============
def fetch_all(force: bool = False) -> pd.DataFrame:
    """拉全部 9 个指标，返回宽表 DataFrame（每列一个指标）

    回退顺序：恒生 → akshare → 本地缓存
    失败原因会写入 meta.json，由 get_update_status() 暴露给 UI（不再静默）
    """
    if not force and _cache_age_hours(CACHE_FILE) < CACHE_MAX_AGE_HOURS:
        print(f"  ✓ 缓存新鲜（{_cache_age_hours(CACHE_FILE):.1f} 小时前），跳过拉取")
        return _load_cache()

    errors = []
    # --- 源 1：恒生 ---
    try:
        print("  ⏳ 源1 恒生金融数据库...")
        df_wide, prov = _fetch_hengsheng()
        # 恒生只返回 2013 起的数据，必须与现有基线合并，否则会覆盖掉 1970 起的历史
        base = _load_cache() if CACHE_FILE.exists() else None
        if base is not None and not base.empty:
            import data_source_akshare as aks
            df_wide = aks.merge_with_base(df_wide, base, provenance=prov)
        _save(df_wide, source="hengsheng")
        _write_meta(last_success_at=datetime.now().isoformat(timespec="seconds"),
                    last_source="hengsheng", last_error=None, last_error_at=None,
                    last_error_source=None, provenance=prov, partial_errors=None)
        print(f"  ✓ 恒生拉取成功 {len(df_wide)} 行")
        return _load_cache()
    except Exception as e:
        msg = f"{type(e).__name__}: {str(e)[:300]}"
        errors.append(("恒生", msg))
        print(f"  ⚠ 恒生不可用 → {msg}")

    # --- 源 2：akshare ---
    try:
        print("  ⏳ 源2 akshare/新浪/中债/ECB...")
        df_wide, prov, failures = _fetch_akshare()
        _save(df_wide, source="akshare")
        _write_meta(last_success_at=datetime.now().isoformat(timespec="seconds"),
                    last_source="akshare", last_error=None, last_error_at=None,
                    last_error_source=None, provenance=prov,
                    partial_errors=(failures or None))
        if failures:
            print(f"  ⚠ 部分指标全部候选源失败（沿用旧值）: {', '.join(failures)}")
        print(f"  ✓ akshare 拉取成功 {len(df_wide)} 行")
        return _load_cache()
    except Exception as e:
        msg = f"{type(e).__name__}: {str(e)[:300]}"
        errors.append(("akshare", msg))
        print(f"  ⚠ akshare 不可用 → {msg}")

    # --- 兜底：本地缓存 ---
    err_text = " | ".join(f"{n}: {m}" for n, m in errors)
    if CACHE_FILE.exists():
        age = _cache_age_hours(CACHE_FILE)
        print(f"  ⚠ 全部数据源失败（{err_text}），fallback 到 {age:.1f} 小时前的本地缓存")
        _write_meta(last_error=err_text,
                    last_error_at=datetime.now().isoformat(timespec="seconds"),
                    last_error_source="all")
        return _load_cache()

    _write_meta(last_error=err_text,
                last_error_at=datetime.now().isoformat(timespec="seconds"),
                last_error_source="all")
    raise RuntimeError(f"所有数据源均失败且无本地缓存：{err_text}")


def _save(df_wide: pd.DataFrame, source: str):
    """落盘 + 记录来源 + 完整性检查"""
    df_wide = df_wide.sort_index()
    df_wide.to_csv(CACHE_FILE)
    print(f"  ✓ 已缓存到 {CACHE_FILE.name}（源: {source}）")

    # ⚠️ 完整性闸（2026-11-28 新增）：价格序列连续上千天不变 = 污染
    #    历史教训：GC/CU/DXY/SP500 曾在 1990-2000 被冻结，还造出 −27.78% 假跳空，
    #    且静默传播了很久。这里不阻断刷新，但结果必须写进 meta.json 让页面可见。
    try:
        import data_integrity
        integ = data_integrity.check_dataframe(df_wide)
        if not integ["ok"]:
            desc = "; ".join(
                f"{p['列']} {p['起']}~{p['止']} 连续{p['连续天数']}天"
                for p in integ["freezes"]
            )
            print(f"  ⚠ 数据完整性告警：检测到 {len(integ['freezes'])} 处冻结段 → {desc}")
            _write_meta(integrity={"ok": False, "freezes": integ["freezes"],
                                    "checked_at": datetime.now().isoformat(timespec="seconds")})
        else:
            print("  ✓ 数据完整性检查通过（无冻结段）")
            _write_meta(integrity={"ok": True, "freezes": [],
                                    "checked_at": datetime.now().isoformat(timespec="seconds")})
    except Exception as e:
        print(f"  (完整性检查跳过: {type(e).__name__}: {e})")


def _load_cache() -> pd.DataFrame:
    """读本地缓存"""
    df = pd.read_csv(CACHE_FILE, index_col=0, parse_dates=True)
    return df


def get_update_status() -> dict:
    """返回缓存状态用于面板展示（含数据源与失败原因）"""
    meta = _read_meta()
    status = {
        "updated_at": None,
        "age_hours": float("inf"),
        "fresh": False,
        "source": meta.get("last_source", "unknown"),
        "last_success_at": meta.get("last_success_at"),
        "last_error": meta.get("last_error"),
        "last_error_at": meta.get("last_error_at"),
        "provenance": meta.get("provenance") or {},
        "partial_errors": meta.get("partial_errors") or {},
        "integrity": meta.get("integrity") or {},
    }
    if CACHE_FILE.exists():
        mtime = datetime.fromtimestamp(CACHE_FILE.stat().st_mtime)
        status["updated_at"] = mtime
        status["age_hours"] = _cache_age_hours(CACHE_FILE)
        status["fresh"] = status["age_hours"] < CACHE_MAX_AGE_HOURS
    return status


if __name__ == "__main__":
    print("=" * 60)
    print("自动拉数据（多源回退）")
    print("=" * 60)
    df = fetch_all(force=True)
    st = get_update_status()
    print(f"\n汇总：{len(df)} 个交易日 × {len(df.columns)} 个指标")
    print(f"时间范围：{df.index.min().date()} ~ {df.index.max().date()}")
    print(f"数据源：{st['source']}   缓存年龄：{st['age_hours']:.1f} 小时")
    if st.get("last_error"):
        print(f"⚠ 上次错误：{st['last_error']}")
    print("\n最新一日指标：")
    last = df.iloc[-1]
    for ind in INDICATORS:
        key = ind["key"]
        if key in last.index and pd.notna(last[key]):
            print(f"  {ind['alias']:15s} ({ind['name']:30s}) = {last[key]:>10.4f} {ind['unit']}")
