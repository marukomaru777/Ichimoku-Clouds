"""Plotly 圖表。配色沿用台股慣例：紅漲綠跌，多頭雲為紅、空頭雲為綠。"""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

UP = "#e5484d"
DOWN = "#2f9e63"
CLOUD_BULL = "rgba(229, 72, 77, 0.16)"
CLOUD_BEAR = "rgba(47, 158, 99, 0.16)"

LINES = {
    "tenkan": ("轉換線", "#2563eb"),
    "kijun": ("基準線", "#d97706"),
    "span_a": ("先行帶 A", "#be185d"),
    "span_b": ("先行帶 B", "#0f766e"),
    "chikou": ("遲行線", "#7c3aed"),
}


def _rangebreaks(index: pd.DatetimeIndex) -> list[dict]:
    """隱藏週末與資料中缺少的交易日（國定假日、停牌），K 線才不會出現空隙"""
    missing = pd.bdate_range(index[0], index[-1]).difference(index)
    breaks = [dict(bounds=["sat", "mon"])]
    if len(missing):
        breaks.append(dict(values=missing.strftime("%Y-%m-%d").tolist()))
    return breaks


def _cloud_traces(a: pd.Series, b: pd.Series) -> list[go.Scatter]:
    """依先行帶 A/B 的上下關係切段填色"""
    df = pd.DataFrame({"a": a, "b": b}).dropna()
    if df.empty:
        return []
    x = df.index.to_list()
    va, vb = df["a"].to_numpy(), df["b"].to_numpy()
    bull = va >= vb
    traces, shown, start = [], set(), 0
    for i in range(1, len(df) + 1):
        if i < len(df) and bull[i] == bull[start]:
            continue
        end = min(i + 1, len(df))           # 多取一點，讓相鄰區段接起來
        xs = x[start:end]
        is_bull = bool(bull[start])
        name = "多頭雲" if is_bull else "空頭雲"
        traces.append(go.Scatter(
            x=xs + xs[::-1], y=np.r_[va[start:end], vb[start:end][::-1]],
            fill="toself", fillcolor=CLOUD_BULL if is_bull else CLOUD_BEAR,
            line=dict(width=0), hoverinfo="skip", mode="lines",
            name=name, legendgroup=name, showlegend=name not in shown,
        ))
        shown.add(name)
        start = i
    return traces


def ichimoku_figure(ind: pd.DataFrame, future: pd.DataFrame, chikou: pd.Series, *,
                    view_start=None, crosses: pd.Series | None = None, trades=None,
                    highlight: str | None = None, show_volume: bool = True,
                    height: int = 640, title: str | None = None) -> go.Figure:
    """
    K 線 + 一目均衡表五條線 + 雲（含未來 26 天）。
    crosses：tk_cross 的結果，用來標示交叉點；trades：回測交易，用來標示進出場。
    highlight：指定一條線加粗，其餘淡化（首頁教學用）。
    """
    view = ind.loc[view_start:] if view_start is not None else ind
    view = view.dropna(subset=["tenkan", "kijun"])
    chik = chikou.loc[view.index[0]:]

    rows = 2 if show_volume else 1
    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, vertical_spacing=0.03,
                        row_heights=[0.8, 0.2] if show_volume else [1.0])

    # 雲（目前 + 未來 26 天）
    span_a = pd.concat([view["span_a"], future["span_a"]])
    span_b = pd.concat([view["span_b"], future["span_b"]])
    cloud_opacity = 1.0 if highlight in (None, "span_a", "span_b") else 0.45
    for tr in _cloud_traces(span_a, span_b):
        tr.opacity = cloud_opacity
        fig.add_trace(tr, row=1, col=1)

    fig.add_trace(go.Candlestick(
        x=view.index, open=view["Open"], high=view["High"], low=view["Low"], close=view["Close"],
        increasing=dict(line=dict(color=UP), fillcolor=UP),
        decreasing=dict(line=dict(color=DOWN), fillcolor=DOWN),
        name="K 線", opacity=1.0 if highlight is None else 0.55,
    ), row=1, col=1)

    series = {"tenkan": view["tenkan"], "kijun": view["kijun"],
              "span_a": span_a, "span_b": span_b, "chikou": chik}
    for key, s in series.items():
        label, color = LINES[key]
        thin = key in ("span_a", "span_b")
        if highlight is None:
            width, opacity = (1.0 if thin else 1.6), 1.0
        else:
            width, opacity = (3.0, 1.0) if key == highlight else (1.0, 0.25)
        fig.add_trace(go.Scatter(
            x=s.index, y=s, mode="lines", name=label, opacity=opacity,
            line=dict(color=color, width=width, dash="dot" if key == "chikou" else None),
            hovertemplate=f"{label} %{{y:,.2f}}<extra></extra>",
        ), row=1, col=1)

    if crosses is not None:
        cx = crosses.loc[view.index]
        for val, label, symbol, col, ycol, pad in [
            (1, "黃金交叉", "triangle-up", UP, "Low", 0.985),
            (-1, "死亡交叉", "triangle-down", DOWN, "High", 1.015),
        ]:
            pts = view.loc[cx[cx == val].index]
            fig.add_trace(go.Scatter(
                x=pts.index, y=pts[ycol] * pad, mode="markers", name=label,
                marker=dict(symbol=symbol, size=10, color=col, line=dict(width=1, color="white")),
                hovertemplate=f"{label} %{{x|%Y-%m-%d}}<extra></extra>",
            ), row=1, col=1)

    if trades:
        entries = pd.DataFrame([(t.entry_date, t.entry_price, t.side) for t in trades],
                               columns=["d", "p", "side"])
        exits = pd.DataFrame([(t.exit_date, t.exit_price, t.reason, t.ret) for t in trades],
                             columns=["d", "p", "reason", "ret"])
        fig.add_trace(go.Scatter(
            x=entries["d"], y=entries["p"], mode="markers", name="進場",
            marker=dict(symbol=np.where(entries["side"] == 1, "triangle-up", "triangle-down"),
                        size=11, color="#111827", line=dict(width=1, color="white")),
            hovertemplate="進場 %{x|%Y-%m-%d} @ %{y:,.2f}<extra></extra>",
        ), row=1, col=1)
        fig.add_trace(go.Scatter(
            x=exits["d"], y=exits["p"], mode="markers", name="出場",
            marker=dict(symbol="x", size=10, color="#111827"),
            customdata=np.c_[exits["reason"], exits["ret"]],
            hovertemplate="出場 %{x|%Y-%m-%d} @ %{y:,.2f}<br>%{customdata[0]}，報酬 %{customdata[1]:.2%}<extra></extra>",
        ), row=1, col=1)

    if show_volume and "Volume" in view:
        colors = np.where(view["Close"] >= view["Open"], UP, DOWN)
        fig.add_trace(go.Bar(x=view.index, y=view["Volume"] / 1000, marker_color=colors,
                             name="成交量（張）", showlegend=False,
                             hovertemplate="%{y:,.0f} 張<extra></extra>"), row=2, col=1)

    all_dates = view.index.append(future.index)
    fig.update_xaxes(rangebreaks=_rangebreaks(all_dates), rangeslider_visible=False)
    fig.update_layout(
        height=height, title=title, hovermode="x unified",
        margin=dict(l=10, r=10, t=40 if title else 10, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0),
        template="plotly_white",
    )
    return fig


def equity_figure(strategy: pd.Series, benchmark: pd.Series, height: int = 360) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=strategy.index, y=strategy - 1, name="策略", line=dict(color="#2563eb", width=2)))
    fig.add_trace(go.Scatter(x=benchmark.index, y=benchmark - 1, name="買進持有", line=dict(color="#9ca3af", width=1.5)))
    fig.update_layout(height=height, hovermode="x unified", template="plotly_white",
                      yaxis=dict(tickformat=".0%", title="累積報酬"),
                      margin=dict(l=10, r=10, t=10, b=10),
                      legend=dict(orientation="h", yanchor="bottom", y=1.01, x=0))
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    return fig


def heatmap_figure(grid: pd.DataFrame, current: tuple[float, float] | None = None,
                   height: int = 420) -> go.Figure:
    """停損（列）× 停利（欄）的總報酬。紅為正、綠為負。"""
    z = grid.to_numpy(dtype=float)
    lim = float(np.nanmax(np.abs(z))) or 1.0
    fig = go.Figure(go.Heatmap(
        z=z, x=[f"{v:.0%}" for v in grid.columns], y=[f"{v:.0%}" for v in grid.index],
        colorscale=[[0, DOWN], [0.5, "#f8fafc"], [1, UP]], zmin=-lim, zmax=lim,
        text=[[f"{v:.0%}" for v in row] for row in z], texttemplate="%{text}",
        hovertemplate="停損 %{y}、停利 %{x}<br>總報酬 %{z:.2%}<extra></extra>",
        colorbar=dict(tickformat=".0%"),
    ))
    if current is not None:
        sl, tp = current
        fig.add_trace(go.Scatter(x=[f"{tp:.0%}"], y=[f"{sl:.0%}"], mode="markers",
                                 marker=dict(symbol="square-open", size=28, color="#111827", line=dict(width=2)),
                                 hoverinfo="skip", showlegend=False))
    fig.update_layout(height=height, template="plotly_white",
                      xaxis_title="停利", yaxis_title="停損", margin=dict(l=10, r=10, t=10, b=10))
    return fig
