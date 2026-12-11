"""
事件驅動回測：轉換線/基準線交叉進場，停利、停損、反向交叉出場。

時間假設（避免偷看未來）：
  - 訊號用第 t 天收盤後的資料判斷
  - 第 t+1 天開盤成交
  - 同一時間最多持有一個部位
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .signals import tk_cross


@dataclass(frozen=True)
class EntryRules:
    require_kijun_side: bool = True     # 收盤需在基準線同側
    require_cloud_side: bool = True     # 收盤需在雲外側（多：雲上；空：雲下）
    require_chikou: bool = False        # 遲行線確認（收盤 vs 26 天前收盤）
    allow_short: bool = False           # 是否允許放空


@dataclass(frozen=True)
class ExitRules:
    min_hold: int = 1                   # 最低持倉天數，滿 n 天後才開始檢查出場
    stop_loss: float = 0.08             # 停損（0 代表不設）
    take_profit: float = 0.15           # 停利（0 代表不設）
    exit_on_reverse: bool = True        # 反向交叉出場


@dataclass(frozen=True)
class Costs:
    fee_rate: float = 0.001425          # 券商手續費（買賣各一次）
    fee_discount: float = 1.0           # 手續費折扣，例如 0.28 = 2.8 折
    tax_rate: float = 0.003             # 證交稅（賣出時收）

    @property
    def fee(self) -> float:
        return self.fee_rate * self.fee_discount


@dataclass
class Trade:
    side: int
    signal_date: pd.Timestamp
    entry_date: pd.Timestamp
    entry_price: float
    exit_date: pd.Timestamp
    exit_price: float
    reason: str
    ret: float                          # 扣除成本後報酬
    days: int                           # 持有交易日數


def entry_signals(ind: pd.DataFrame, rules: EntryRules = EntryRules()) -> pd.Series:
    cross = tk_cross(ind)
    c = ind["Close"]
    long_ = cross == 1
    short = cross == -1
    if rules.require_kijun_side:
        long_ &= c > ind["kijun"]
        short &= c < ind["kijun"]
    if rules.require_cloud_side:
        long_ &= c > ind["cloud_top"]
        short &= c < ind["cloud_bottom"]
    if rules.require_chikou:
        long_ &= c > ind["chikou_ref"]
        short &= c < ind["chikou_ref"]
    if not rules.allow_short:
        short &= False
    return pd.Series(np.select([long_, short], [1, -1], 0), index=ind.index)


def net_return(side: int, entry: float, exit_: float, costs: Costs) -> float:
    f, t = costs.fee, costs.tax_rate
    if side == 1:   # 買進 → 賣出（賣出收稅）
        return exit_ * (1 - f - t) / (entry * (1 + f)) - 1
    # 融券賣出（收稅）→ 買回
    return (entry * (1 - f - t) - exit_ * (1 + f)) / entry


def run(ind: pd.DataFrame, signals: pd.Series,
        exit_rules: ExitRules = ExitRules(), costs: Costs = Costs()) -> list[Trade]:
    o = ind["Open"].to_numpy()
    c = ind["Close"].to_numpy()
    tk = ind["tenkan"].to_numpy()
    kj = ind["kijun"].to_numpy()
    sig = signals.to_numpy()
    dates = ind.index
    n_days = len(ind)
    sl, tp = exit_rules.stop_loss, exit_rules.take_profit

    trades: list[Trade] = []
    busy_until = -1
    for s in np.flatnonzero(sig):
        f = s + 1                                   # 進場日
        if s <= busy_until or f >= n_days - 1:
            continue
        side = int(sig[s])
        entry = o[f]
        exit_day, reason = n_days - 1, "期末平倉"
        for d in range(f + exit_rules.min_hold - 1, n_days - 1):
            r = side * (c[d] - entry) / entry
            if tp > 0 and r >= tp:
                exit_day, reason = d + 1, "停利"
                break
            if sl > 0 and r <= -sl:
                exit_day, reason = d + 1, "停損"
                break
            if exit_rules.exit_on_reverse and (tk[d] < kj[d] if side == 1 else tk[d] > kj[d]):
                exit_day, reason = d + 1, "反向交叉"
                break
        trades.append(Trade(
            side=side, signal_date=dates[s], entry_date=dates[f], entry_price=float(entry),
            exit_date=dates[exit_day], exit_price=float(o[exit_day]), reason=reason,
            ret=net_return(side, entry, o[exit_day], costs), days=exit_day - f,
        ))
        busy_until = exit_day - 1                   # 出場當天收盤後可以再出現新訊號
    return trades


def equity_curve(ind: pd.DataFrame, trades: list[Trade]) -> pd.Series:
    """每日淨值（持倉期間以收盤價計算未實現損益），起始 = 1"""
    c = ind["Close"]
    eq = pd.Series(np.nan, index=ind.index)
    eq.iloc[0] = 1.0
    level = 1.0
    for t in trades:
        hold = c.loc[t.entry_date:t.exit_date].iloc[:-1]
        eq.loc[hold.index] = level * (1 + t.side * (hold - t.entry_price) / t.entry_price)
        level *= 1 + t.ret
        eq.loc[t.exit_date] = level
    return eq.ffill()


def buy_and_hold(ind: pd.DataFrame, costs: Costs = Costs()) -> pd.Series:
    """第一天開盤買進、持有到最後（含買進手續費；最後一天以扣除賣出成本後計）"""
    c = ind["Close"]
    eq = c / (ind["Open"].iloc[0] * (1 + costs.fee))
    eq.iloc[-1] *= 1 - costs.fee - costs.tax_rate
    return eq


def performance(eq: pd.Series, trades: list[Trade] | None = None) -> dict:
    daily = eq.pct_change().dropna()
    years = max(len(eq) / 252, 1e-9)
    total = eq.iloc[-1] / eq.iloc[0] - 1
    stats = {
        "總報酬": total,
        "年化報酬": (1 + total) ** (1 / years) - 1 if total > -1 else -1.0,
        "最大回撤": float((eq / eq.cummax() - 1).min()),
        "夏普值": float(daily.mean() / daily.std() * np.sqrt(252)) if daily.std() > 0 else np.nan,
    }
    if trades is not None:
        rets = np.array([t.ret for t in trades])
        stats.update({
            "交易次數": len(trades),
            "勝率": float((rets > 0).mean()) if len(rets) else np.nan,
            "平均每筆報酬": float(rets.mean()) if len(rets) else np.nan,
            "平均持有天數": float(np.mean([t.days for t in trades])) if trades else np.nan,
        })
    return stats


def trades_frame(trades: list[Trade]) -> pd.DataFrame:
    return pd.DataFrame([{
        "方向": "多" if t.side == 1 else "空",
        "訊號日": t.signal_date.date(),
        "進場日": t.entry_date.date(),
        "進場價": t.entry_price,
        "出場日": t.exit_date.date(),
        "出場價": t.exit_price,
        "持有天數": t.days,
        "出場原因": t.reason,
        "報酬率": t.ret,
    } for t in trades])


def grid_search(ind: pd.DataFrame, signals: pd.Series, base: ExitRules, costs: Costs,
                stop_losses: list[float], take_profits: list[float]) -> pd.DataFrame:
    """停損 × 停利 的總報酬矩陣，用來看參數附近是否穩定"""
    out = pd.DataFrame(index=stop_losses, columns=take_profits, dtype=float)
    for sl in stop_losses:
        for tp in take_profits:
            rules = ExitRules(base.min_hold, sl, tp, base.exit_on_reverse)
            trades = run(ind, signals, rules, costs)
            out.loc[sl, tp] = float(np.prod([1 + t.ret for t in trades]) - 1) if trades else 0.0
    return out
