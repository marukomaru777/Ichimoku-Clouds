"""資料來源：股票清單（FinMind）與日 K（Yahoo Finance）"""
import re

import numpy as np
import pandas as pd
import requests

FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
MARKET_SUFFIX = {"twse": ".TW", "tpex": ".TWO"}
CODE_PATTERN = re.compile(r"\d{4,6}[A-Z]?")


def fetch_stock_list(timeout: float = 10) -> pd.DataFrame | None:
    """上市櫃股票與 ETF 清單：stock_id, stock_name, market, industry。失敗時回傳 None。"""
    try:
        resp = requests.get(FINMIND_URL, params={"dataset": "TaiwanStockInfo"}, timeout=timeout)
        resp.raise_for_status()
        df = pd.DataFrame(resp.json().get("data", []))
    except (requests.RequestException, ValueError):
        return None
    if df.empty or not {"stock_id", "stock_name", "type"} <= set(df.columns):
        return None
    df = df[df["type"].isin(MARKET_SUFFIX) & df["stock_id"].str.fullmatch(CODE_PATTERN)]
    df = (df.drop_duplicates("stock_id")
            .rename(columns={"type": "market", "industry_category": "industry"})
            .reindex(columns=["stock_id", "stock_name", "market", "industry"])
            .sort_values("stock_id")
            .reset_index(drop=True))
    return df


def download_prices(symbol: str, start, end, adjusted: bool = False) -> pd.DataFrame:
    """從 Yahoo Finance 下載日 K，回傳 Open/High/Low/Close/Volume；查無資料時回傳空表。"""
    import yfinance as yf

    try:
        df = yf.download(symbol, start=start, end=end, auto_adjust=adjusted,
                         multi_level_index=False, progress=False, threads=False)
    except Exception:  # yfinance 的錯誤型別因版本而異
        return pd.DataFrame()
    if df is None or df.empty:
        return pd.DataFrame()
    df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Open", "High", "Low", "Close"])
    df = df[df["Close"] > 0]
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    df.index = pd.to_datetime(df.index).normalize()
    df.index.name = "Date"
    return df[~df.index.duplicated(keep="last")]


FINMIND_COLUMNS = {"open": "Open", "max": "High", "min": "Low", "close": "Close", "Trading_Volume": "Volume"}


def parse_finmind_prices(raw: pd.DataFrame) -> pd.DataFrame:
    """把 FinMind TaiwanStockPrice 的欄位轉成與 Yahoo 相同的格式"""
    if raw.empty or not (set(FINMIND_COLUMNS) | {"date"}) <= set(raw.columns):
        return pd.DataFrame()
    df = raw.rename(columns=FINMIND_COLUMNS)
    df.index = pd.to_datetime(df["date"])
    df.index.name = "Date"
    df = df[list(FINMIND_COLUMNS.values())].astype(float)
    df = df[(df["Open"] > 0) & (df["Close"] > 0)]          # 停牌日的價格為 0
    return df[~df.index.duplicated(keep="last")].sort_index()


def download_finmind(code: str, start, end, timeout: float = 15) -> pd.DataFrame:
    """FinMind 台股日 K（原始股價，不需 token，但有請求次數限制）"""
    params = {"dataset": "TaiwanStockPrice", "data_id": code,
              "start_date": str(pd.Timestamp(start).date()), "end_date": str(pd.Timestamp(end).date())}
    try:
        resp = requests.get(FINMIND_URL, params=params, timeout=timeout)
        resp.raise_for_status()
        raw = pd.DataFrame(resp.json().get("data", []))
    except (requests.RequestException, ValueError):
        return pd.DataFrame()
    return parse_finmind_prices(raw)


def load(code: str, start, end, market: str | None = None, adjusted: bool = False) -> tuple[pd.DataFrame, str]:
    """
    依台股代號下載資料，回傳 (資料, 資料來源說明)；查無資料時回傳空表。

    1. Yahoo Finance：已知市場別時直接用對應後綴，否則依序嘗試上市（.TW）與上櫃（.TWO）
    2. Yahoo 無法取得時（例如雲端主機被限制請求頻率），改用 FinMind。
       FinMind 免費資料只有原始股價，因此要求還原股價時不使用備援，以免結果與設定不符。
    """
    suffixes = [MARKET_SUFFIX[market]] if market in MARKET_SUFFIX else [".TW", ".TWO"]
    for suffix in suffixes:
        df = download_prices(f"{code}{suffix}", start, end, adjusted)
        if not df.empty:
            return df, f"Yahoo Finance（{code}{suffix}）"
    if not adjusted:
        df = download_finmind(code, start, end)
        if not df.empty:
            return df, f"FinMind（{code}）"
    return pd.DataFrame(), ""


def demo_prices(n: int = 500, seed: int = 7, start: str = "2023-01-02") -> pd.DataFrame:
    """離線示範用的模擬日 K（隨機漫步，含一段上漲與一段下跌）"""
    rng = np.random.default_rng(seed)
    drift = np.r_[np.full(n // 3, 0.0015), np.full(n // 3, -0.0012), np.full(n - 2 * (n // 3), 0.0008)]
    close = 500 * np.exp(np.cumsum(drift + rng.normal(0, 0.014, n)))
    open_ = close * (1 + rng.normal(0, 0.005, n))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.007, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.007, n)))
    idx = pd.bdate_range(start, periods=n, name="Date")
    vol = rng.integers(20_000, 60_000, n) * 1000
    return pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol}, index=idx)
