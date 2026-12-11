import numpy as np
import pandas as pd
import pytest

from ichimoku import backtest as bt
from ichimoku.data import demo_prices
from ichimoku.indicators import IchimokuParams, chikou_line, compute, future_cloud, midpoint
from ichimoku.signals import cross_history, current_status, tk_cross

P = IchimokuParams()


@pytest.fixture(scope="module")
def ind():
    return compute(demo_prices(400), P)


def flat_frame(closes, opens=None):
    closes = np.asarray(closes, dtype=float)
    opens = closes if opens is None else np.asarray(opens, dtype=float)
    idx = pd.bdate_range("2024-01-01", periods=len(closes))
    return pd.DataFrame({"Open": opens, "High": np.maximum(opens, closes), "Low": np.minimum(opens, closes),
                         "Close": closes, "Volume": 1000}, index=idx)


# ---------------------------------------------------------------- indicators
def test_midpoint_matches_manual():
    df = demo_prices(60)
    got = midpoint(df["High"], df["Low"], 9).iloc[20]
    want = (df["High"].iloc[12:21].max() + df["Low"].iloc[12:21].min()) / 2
    assert got == pytest.approx(want)


def test_spans_are_shifted_forward(ind):
    t = 200
    assert ind["span_a"].iloc[t] == pytest.approx(ind["span_a_raw"].iloc[t - P.shift])
    assert ind["span_b"].iloc[t] == pytest.approx(ind["span_b_raw"].iloc[t - P.shift])


def test_first_cloud_after_warmup(ind):
    first = ind["cloud_top"].first_valid_index()
    assert ind.index.get_loc(first) == P.senkou_b - 1 + P.shift


def test_future_cloud(ind):
    fut = future_cloud(ind, P)
    assert len(fut) == P.shift
    assert fut.index[0] > ind.index[-1]
    assert fut["span_a"].iloc[-1] == pytest.approx(ind["span_a_raw"].iloc[-1])


def test_chikou_is_close_moved_back(ind):
    ch = chikou_line(ind, P)
    assert ch.iloc[0] == pytest.approx(ind["Close"].iloc[P.shift])
    assert ch.index[-1] == ind.index[-1 - P.shift]


# ---------------------------------------------------------------- signals
def test_tk_cross_detects_both_directions(ind):
    cross = tk_cross(ind)
    above = ind["tenkan"] > ind["kijun"]
    for d in cross[cross == 1].index:
        i = ind.index.get_loc(d)
        assert above.iloc[i] and not above.iloc[i - 1]
    assert (cross == 1).any() and (cross == -1).any()


def test_status_and_history_run(ind):
    status = current_status(ind, future_cloud(ind, P))
    assert len(status["checks"]) == 4
    hist = cross_history(ind)
    assert set(hist["強弱"]) <= {"強", "中", "弱"}


# ---------------------------------------------------------------- backtest
def test_net_return_costs():
    c = bt.Costs()
    assert bt.net_return(1, 100, 100, c) < 0                  # 平盤出場要扣成本
    assert bt.net_return(1, 100, 110, c) == pytest.approx(110 * (1 - c.fee - c.tax_rate) / (100 * (1 + c.fee)) - 1)
    assert bt.net_return(-1, 100, 90, c) > 0                  # 放空下跌要賺錢
    assert bt.net_return(-1, 100, 110, c) < 0


def test_stop_loss_exit_next_open():
    df = flat_frame([100] * 5 + [90] * 5, opens=[100] * 5 + [91] * 5)
    ind = df.assign(tenkan=1.0, kijun=0.0)                    # 不觸發反向交叉
    sig = pd.Series(0, index=df.index)
    sig.iloc[0] = 1
    trades = bt.run(ind, sig, bt.ExitRules(1, 0.05, 0.5, True), bt.Costs(fee_rate=0, tax_rate=0))
    t = trades[0]
    assert t.reason == "停損"
    assert t.entry_date == df.index[1] and t.exit_date == df.index[6]
    assert t.ret == pytest.approx(-0.09)


def test_min_hold_delays_exit():
    df = flat_frame([100] * 12)
    ind = df.assign(tenkan=0.0, kijun=1.0)                    # 一進場就是反向交叉
    sig = pd.Series(0, index=df.index)
    sig.iloc[0] = 1
    t = bt.run(ind, sig, bt.ExitRules(5, 0, 0, True))[0]
    assert t.reason == "反向交叉" and t.days == 5


def test_positions_do_not_overlap(ind):
    sig = bt.entry_signals(ind, bt.EntryRules(False, False, False, True))
    trades = bt.run(ind, sig, bt.ExitRules(1, 0.05, 0.1, True))
    for a, b in zip(trades, trades[1:]):
        assert b.entry_date > a.exit_date or b.signal_date >= a.exit_date


def test_equity_matches_compounded_trades(ind):
    sig = bt.entry_signals(ind)
    trades = bt.run(ind, sig)
    eq = bt.equity_curve(ind, trades)
    assert eq.iloc[-1] == pytest.approx(np.prod([1 + t.ret for t in trades]))


def test_long_only_has_no_short(ind):
    sig = bt.entry_signals(ind, bt.EntryRules(allow_short=False))
    assert (sig >= 0).all()


# ---------------------------------------------------------------- data
def test_parse_finmind_prices():
    from ichimoku.data import parse_finmind_prices
    raw = pd.DataFrame({
        "date": ["2024-01-03", "2024-01-02", "2024-01-04"],
        "stock_id": ["2330"] * 3,
        "Trading_Volume": [1000, 2000, 0],
        "open": [590.0, 593.0, 0.0], "max": [593.0, 595.0, 0.0],
        "min": [584.0, 589.0, 0.0], "close": [586.0, 593.0, 0.0],
    })
    df = parse_finmind_prices(raw)
    assert list(df.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert len(df) == 2 and df.index.is_monotonic_increasing      # 去掉停牌日並排序
    assert df.loc["2024-01-03", "High"] == 593.0


def test_parse_finmind_rejects_unexpected_schema():
    from ichimoku.data import parse_finmind_prices
    assert parse_finmind_prices(pd.DataFrame({"date": ["2024-01-02"], "price": [1.0]})).empty
