"""交叉訊號與目前狀態判讀"""
from dataclasses import dataclass

import numpy as np
import pandas as pd


def tk_cross(ind: pd.DataFrame) -> pd.Series:
    """轉換線穿越基準線：1 = 黃金交叉，-1 = 死亡交叉，0 = 無"""
    t, k = ind["tenkan"], ind["kijun"]
    up = (t.shift(1) <= k.shift(1)) & (t > k)
    down = (t.shift(1) >= k.shift(1)) & (t < k)
    return pd.Series(np.select([up, down], [1, -1], 0), index=ind.index)


def cross_strength(ind: pd.DataFrame) -> pd.Series:
    """經典分級：交叉發生在雲上方/雲中/雲下方 → 強/中/弱（以多頭為例，空頭相反）"""
    cross = tk_cross(ind)
    c, top, bot = ind["Close"], ind["cloud_top"], ind["cloud_bottom"]
    above, below = c > top, c < bot
    strength = np.where(
        cross == 1, np.select([above, below], ["強", "弱"], "中"),
        np.where(cross == -1, np.select([below, above], ["強", "弱"], "中"), ""),
    )
    return pd.Series(strength, index=ind.index)


def forward_returns(ind: pd.DataFrame, horizons=(5, 20, 60)) -> pd.DataFrame:
    """每一天收盤之後 N 個交易日的報酬（只用於事後統計，不可當作訊號）"""
    c = ind["Close"]
    return pd.DataFrame({f"{h}日後報酬": c.shift(-h) / c - 1 for h in horizons}, index=ind.index)


def cross_history(ind: pd.DataFrame, horizons=(5, 20, 60)) -> pd.DataFrame:
    """所有轉換線/基準線交叉事件，附上強弱分級與之後的實際漲跌"""
    cross = tk_cross(ind)
    mask = cross != 0
    out = pd.DataFrame({
        "類型": np.where(cross[mask] == 1, "黃金交叉", "死亡交叉"),
        "強弱": cross_strength(ind)[mask],
        "收盤": ind["Close"][mask],
    }, index=ind.index[mask])
    out.index.name = "日期"
    return out.join(forward_returns(ind, horizons))


@dataclass
class Check:
    name: str
    state: int      # 1 偏多 / 0 中性 / -1 偏空
    detail: str


def current_status(ind: pd.DataFrame, future: pd.DataFrame) -> dict:
    """最新一根 K 棒的判讀結果"""
    last = ind.iloc[-1]
    c = last["Close"]
    checks = []

    # 1. 價格與雲
    if c > last["cloud_top"]:
        checks.append(Check("價格與雲", 1, f"收盤 {c:,.2f} 在雲上方（雲頂 {last['cloud_top']:,.2f}），雲是下方支撐"))
    elif c < last["cloud_bottom"]:
        checks.append(Check("價格與雲", -1, f"收盤 {c:,.2f} 在雲下方（雲底 {last['cloud_bottom']:,.2f}），雲是上方壓力"))
    else:
        checks.append(Check("價格與雲", 0, f"收盤 {c:,.2f} 在雲裡（{last['cloud_bottom']:,.2f}–{last['cloud_top']:,.2f}），方向不明"))

    # 2. 轉換線 vs 基準線
    cross = tk_cross(ind)
    crossed = cross[cross != 0]
    since = ""
    if len(crossed):
        d = crossed.index[-1]
        kind = "黃金交叉" if crossed.iloc[-1] == 1 else "死亡交叉"
        ago = len(ind.loc[d:]) - 1
        since = f"；最近一次{kind}在 {d:%Y-%m-%d}（{'今天' if ago == 0 else f'{ago} 個交易日前'}）"
    if last["tenkan"] > last["kijun"]:
        checks.append(Check("轉換線 × 基準線", 1, f"轉換線 {last['tenkan']:,.2f} > 基準線 {last['kijun']:,.2f}，短期動能偏多{since}"))
    elif last["tenkan"] < last["kijun"]:
        checks.append(Check("轉換線 × 基準線", -1, f"轉換線 {last['tenkan']:,.2f} < 基準線 {last['kijun']:,.2f}，短期動能偏空{since}"))
    else:
        checks.append(Check("轉換線 × 基準線", 0, f"轉換線與基準線重疊，動能不明{since}"))

    # 3. 遲行線
    ref = last["chikou_ref"]
    if c > ref:
        checks.append(Check("遲行線", 1, f"今天收盤高於 26 個交易日前（{ref:,.2f}），趨勢確認偏多"))
    elif c < ref:
        checks.append(Check("遲行線", -1, f"今天收盤低於 26 個交易日前（{ref:,.2f}），趨勢確認偏空"))
    else:
        checks.append(Check("遲行線", 0, "今天收盤與 26 個交易日前持平"))

    # 4. 未來雲
    fa, fb = future["span_a"].iloc[-1], future["span_b"].iloc[-1]
    thick = abs(fa - fb) / c
    thick_txt = "厚" if thick > 0.05 else ("薄" if thick < 0.015 else "中等")
    if fa > fb:
        checks.append(Check("未來 26 天的雲", 1, f"多頭雲（先行帶 A > B），厚度{thick_txt}（{thick:.1%}）"))
    elif fa < fb:
        checks.append(Check("未來 26 天的雲", -1, f"空頭雲（先行帶 A < B），厚度{thick_txt}（{thick:.1%}）"))
    else:
        checks.append(Check("未來 26 天的雲", 0, "先行帶 A、B 交會，雲即將變色"))

    core = [ch.state for ch in checks[:3]]
    if all(s == 1 for s in core):
        verdict, tone = "三役好轉", 1
        summary = "價格在雲上、轉換線在基準線上、遲行線在價格上，三項同時偏多，是一目均衡表最強的多頭型態。"
    elif all(s == -1 for s in core):
        verdict, tone = "三役逆轉", -1
        summary = "價格在雲下、轉換線在基準線下、遲行線在價格下，三項同時偏空，是一目均衡表最強的空頭型態。"
    else:
        score = sum(core)
        verdict = "偏多" if score > 0 else ("偏空" if score < 0 else "盤整／分歧")
        tone = int(np.sign(score))
        summary = "三項核心條件沒有一致，趨勢尚未確立，交叉訊號的可靠度較低。"

    return {"checks": checks, "verdict": verdict, "tone": tone, "summary": summary}
