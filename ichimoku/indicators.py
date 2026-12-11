"""一目均衡表指標計算（不依賴 Streamlit，可單獨測試）"""
from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class IchimokuParams:
    tenkan: int = 9      # 轉換線週期
    kijun: int = 26      # 基準線週期，也是先行帶/遲行線的位移天數
    senkou_b: int = 52   # 先行帶 B 週期

    @property
    def shift(self) -> int:
        return self.kijun

    @property
    def warmup(self) -> int:
        """要算出第一朵雲需要的天數"""
        return self.senkou_b + self.shift


def midpoint(high: pd.Series, low: pd.Series, n: int) -> pd.Series:
    """n 期的均衡價 = (n 期最高價 + n 期最低價) / 2"""
    return (high.rolling(n).max() + low.rolling(n).min()) / 2


def compute(df: pd.DataFrame, p: IchimokuParams = IchimokuParams()) -> pd.DataFrame:
    """
    輸入含 Open/High/Low/Close 的日資料，回傳加上指標的新 DataFrame。

    *_raw 欄位：今天算出、但要畫在 26 天「後」的先行帶值。
    span_a / span_b：對齊到今天這根 K 棒的雲（= raw 往後移 26 天）。
    chikou_ref：26 天前的收盤，用來判斷遲行線（遲行線 = 今天收盤畫在 26 天前）。
    """
    out = df.copy()
    h, l, c = df["High"], df["Low"], df["Close"]

    out["tenkan"] = midpoint(h, l, p.tenkan)
    out["kijun"] = midpoint(h, l, p.kijun)
    out["span_a_raw"] = (out["tenkan"] + out["kijun"]) / 2
    out["span_b_raw"] = midpoint(h, l, p.senkou_b)
    out["span_a"] = out["span_a_raw"].shift(p.shift)
    out["span_b"] = out["span_b_raw"].shift(p.shift)
    out["cloud_top"] = out[["span_a", "span_b"]].max(axis=1, skipna=False)
    out["cloud_bottom"] = out[["span_a", "span_b"]].min(axis=1, skipna=False)
    out["chikou_ref"] = c.shift(p.shift)
    return out


def future_cloud(ind: pd.DataFrame, p: IchimokuParams = IchimokuParams()) -> pd.DataFrame:
    """
    最後 26 天算出的先行帶，畫在「未來」26 個交易日。
    未來日期用週一到週五估算（不含台股國定假日）。
    """
    raw = ind[["span_a_raw", "span_b_raw"]].iloc[-p.shift:]
    dates = pd.bdate_range(ind.index[-1] + pd.Timedelta(days=1), periods=len(raw))
    return pd.DataFrame(raw.to_numpy(), index=dates, columns=["span_a", "span_b"])


def chikou_line(ind: pd.DataFrame, p: IchimokuParams = IchimokuParams()) -> pd.Series:
    """遲行線：把收盤價往過去畫 26 天（只能畫圖用，不可放進回測）"""
    c = ind["Close"]
    return pd.Series(c.to_numpy()[p.shift:], index=c.index[:-p.shift], name="chikou")
