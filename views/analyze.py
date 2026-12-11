import datetime as dt

import numpy as np
import pandas as pd
import streamlit as st

import ui
from ichimoku import backtest as bt
from ichimoku.charts import equity_figure, heatmap_figure, ichimoku_figure
from ichimoku.data import CODE_PATTERN
from ichimoku.indicators import IchimokuParams, chikou_line, compute, future_cloud
from ichimoku.signals import cross_history, current_status, tk_cross

PERIODS = {"6 個月": 0.5, "1 年": 1, "2 年": 2, "3 年": 3, "5 年": 5, "10 年": 10}
PCT_COLS = ["5日後報酬", "20日後報酬", "60日後報酬"]

st.title("個股分析與回測")

# ---------------------------------------------------------------- 側邊欄：標的與參數
stocks = ui.stock_list()
with st.sidebar:
    st.header("標的")
    name, market = None, None
    if stocks is not None:
        labels = (stocks["stock_id"] + " " + stocks["stock_name"]).tolist()
        default = next((i for i, s in enumerate(labels) if s.startswith("2330 ")), 0)
        choice = st.selectbox("股票（可輸入代號或名稱搜尋）", labels, index=default)
        code = choice.split(" ", 1)[0]
        row = stocks.loc[stocks["stock_id"] == code].iloc[0]
        name, market = row["stock_name"], row["market"]
    else:
        code = st.text_input("股票代號", "2330", help="上市或上櫃代號，例如 2330、0050、6488").strip().upper()
        st.caption("無法取得股票清單，請直接輸入代號。")

    period = st.selectbox("分析期間", list(PERIODS), index=2)
    adjusted = st.toggle("使用還原股價", value=False,
                         help="開啟後以還原權值股價計算（含除權息），回測報酬會包含股利；關閉則與看盤軟體的價格一致。")

    with st.expander("指標參數"):
        p1 = st.number_input("轉換線週期", 2, 60, 9)
        p2 = st.number_input("基準線週期（也是位移天數）", 5, 120, 26)
        p3 = st.number_input("先行帶 B 週期", 10, 240, 52)

if not CODE_PATTERN.fullmatch(code):
    st.error("股票代號格式不正確，請輸入 4 到 6 碼的台股代號。")
    st.stop()
if not p1 < p2 < p3:
    st.error("指標週期需滿足：轉換線 < 基準線 < 先行帶 B。")
    st.stop()

P = IchimokuParams(int(p1), int(p2), int(p3))
today = dt.date.today()
view_start = pd.Timestamp(today - dt.timedelta(days=int(PERIODS[period] * 365)))
fetch_start = view_start - pd.Timedelta(days=int(P.warmup * 1.6) + 30)   # 預留指標暖機期

with st.spinner("下載股價中"):
    df, source = ui.prices(code, fetch_start.date(), today + dt.timedelta(days=1), market, adjusted)
if df.empty:
    st.error(f"查無 {code} 的股價資料。請確認代號是否正確，或稍後再試（資料來源：Yahoo Finance、FinMind）。"
             + ("目前開啟還原股價，僅能使用 Yahoo Finance；可關閉後再試。" if adjusted else ""))
    st.stop()

ind = compute(df, P)
view = ind.loc[view_start:].dropna(subset=["cloud_top"])
if len(view) < 30:
    st.error("可用資料不足（上市時間太短，或期間太短），請拉長分析期間。")
    st.stop()
fut = future_cloud(ind, P)
chik = chikou_line(ind, P)
status = current_status(ind, fut)
last, prev = ind.iloc[-1], ind.iloc[-2]

# ---------------------------------------------------------------- 概況
st.subheader(f"{code} {name or ''}".strip())
st.caption(f"資料來源 {source}｜資料日期 {ind.index[-1]:%Y-%m-%d}｜"
           f"{'還原股價' if adjusted else '原始股價'}｜參數 {P.tenkan}/{P.kijun}/{P.senkou_b}")

m = st.columns(5)
m[0].metric("收盤價", f"{last['Close']:,.2f}", f"{last['Close'] / prev['Close'] - 1:+.2%}", delta_color="inverse")
m[1].metric("綜合判讀", status["verdict"])
m[2].metric("轉換線", f"{last['tenkan']:,.2f}")
m[3].metric("基準線", f"{last['kijun']:,.2f}")
m[4].metric("今日雲帶", f"{last['cloud_bottom']:,.2f} – {last['cloud_top']:,.2f}")

cols = st.columns(4)
for col, check in zip(cols, status["checks"]):
    with col.container(border=True):
        st.markdown(f"**{check.name}**　{ui.STATE_LABEL[check.state]}")
        st.caption(check.detail)
st.markdown(f"**{status['verdict']}**：{status['summary']}")

tab_chart, tab_hist, tab_bt = st.tabs(["走勢圖", "歷史交叉統計", "策略回測"])

# ---------------------------------------------------------------- 走勢圖
with tab_chart:
    show_cross = st.toggle("標示轉換線與基準線交叉", value=True)
    fig = ichimoku_figure(ind, fut, chik, view_start=view_start,
                          crosses=tk_cross(ind) if show_cross else None, height=680)
    st.plotly_chart(fig, key="main_chart")
    st.caption("圖表右側超出最後一根 K 棒的雲為未來 26 個交易日的先行帶（未來日期以週一至週五估算，未扣除國定假日）。"
               "點選圖例可隱藏或顯示個別線條。")

# ---------------------------------------------------------------- 歷史交叉統計
with tab_hist:
    hist = cross_history(view)
    if hist.empty:
        st.info("此期間內沒有出現轉換線與基準線的交叉。")
    else:
        st.markdown("期間內每一次交叉之後，股價實際走了多少。這是事後統計，用來檢驗交叉訊號在這檔股票上的參考價值。")
        summary = (hist.groupby(["類型", "強弱"])
                       .agg(次數=("收盤", "size"),
                            **{f"{c}平均": (c, "mean") for c in PCT_COLS},
                            **{"20日後上漲比例": ("20日後報酬", lambda s: (s.dropna() > 0).mean() if s.notna().any() else np.nan)})
                       .reindex(pd.MultiIndex.from_product([["黃金交叉", "死亡交叉"], ["強", "中", "弱"]]))
                       .dropna(subset=["次數"]))
        summary["次數"] = summary["次數"].astype(int)
        st.dataframe(summary.style.format({**{f"{c}平均": "{:+.2%}" for c in PCT_COLS},
                                           "20日後上漲比例": "{:.0%}"}, na_rep="—"))
        st.caption("強弱分級：黃金交叉發生在雲上方為強、雲中為中、雲下方為弱；死亡交叉相反。樣本數少時請勿過度解讀。")
        detail = hist.sort_index(ascending=False).reset_index()
        detail["日期"] = detail["日期"].dt.date
        st.dataframe(detail.style.format({"收盤": "{:,.2f}", **{c: "{:+.2%}" for c in PCT_COLS}}, na_rep="—"),
                     hide_index=True)

# ---------------------------------------------------------------- 策略回測
with tab_bt:
    st.markdown("以分析期間內的資料回測「轉換線與基準線交叉」策略。訊號以當日收盤判斷，隔日開盤成交，同一時間最多持有一個部位。")
    c_entry, c_exit, c_cost = st.columns(3, gap="large")
    with c_entry:
        st.markdown("**進場條件**")
        st.checkbox("轉換線與基準線交叉", value=True, disabled=True)
        r_kijun = st.checkbox("收盤需在基準線同側", value=True)
        r_cloud = st.checkbox("收盤需在雲外側（多：雲上；空：雲下）", value=True)
        r_chikou = st.checkbox("遲行線確認（收盤 vs 26 天前）", value=False)
        r_short = st.checkbox("允許放空（死亡交叉放空）", value=False,
                              help="台股放空需融券，另有融券費與借券限制，本回測未計入。")
    with c_exit:
        st.markdown("**出場條件**")
        min_hold = st.slider("最低持倉天數", 1, 60, 1, help="持有滿 N 個交易日後才開始檢查出場條件")
        sl = st.slider("停損（%，0 為不設）", 0, 30, 8) / 100
        tp = st.slider("停利（%，0 為不設）", 0, 60, 15) / 100
        r_reverse = st.checkbox("反向交叉時出場", value=True)
    with c_cost:
        st.markdown("**交易成本**")
        discount = st.slider("手續費折數（10 為不打折）", 1.0, 10.0, 6.0, 0.5) / 10
        st.caption(f"手續費 {0.1425 * discount:.4f}%（買賣各一次），證交稅 0.3%（賣出時）")
        if not adjusted:
            st.caption("目前使用原始股價：除權息日的跳空會被當成價格下跌，且回測不含股利。可在側邊欄改用還原股價。")

    entry = bt.EntryRules(r_kijun, r_cloud, r_chikou, r_short)
    exit_ = bt.ExitRules(min_hold, sl, tp, r_reverse)
    costs = bt.Costs(fee_discount=discount)
    if not (r_reverse or sl or tp):
        st.warning("沒有任何出場條件，所有交易都會持有到期末。")

    signals = bt.entry_signals(view, entry)
    trades = bt.run(view, signals, exit_, costs)
    eq = bt.equity_curve(view, trades)
    bh = bt.buy_and_hold(view, costs)
    s_stats, b_stats = bt.performance(eq, trades), bt.performance(bh)

    if not trades:
        st.info("此期間內沒有符合進場條件的訊號。可以放寬進場條件，或拉長分析期間。")
    else:
        k = st.columns(6)
        k[0].metric("策略總報酬", f"{s_stats['總報酬']:+.2%}",
                    f"{s_stats['總報酬'] - b_stats['總報酬']:+.2%} vs 買進持有", delta_color="inverse")
        k[1].metric("年化報酬", f"{s_stats['年化報酬']:+.2%}")
        k[2].metric("最大回撤", f"{s_stats['最大回撤']:.2%}")
        k[3].metric("夏普值", f"{s_stats['夏普值']:.2f}")
        k[4].metric("交易次數", s_stats["交易次數"])
        k[5].metric("勝率", f"{s_stats['勝率']:.0%}")

        compare = pd.DataFrame({"策略": s_stats, "買進持有": b_stats}).reindex(
            ["總報酬", "年化報酬", "最大回撤", "夏普值", "交易次數", "勝率", "平均每筆報酬", "平均持有天數"])
        fmt = {"總報酬": "{:+.2%}", "年化報酬": "{:+.2%}", "最大回撤": "{:.2%}", "夏普值": "{:.2f}",
               "交易次數": "{:.0f}", "勝率": "{:.0%}", "平均每筆報酬": "{:+.2%}", "平均持有天數": "{:.1f}"}
        compare_txt = compare.apply(lambda r: r.map(lambda v: "—" if pd.isna(v) else fmt[r.name].format(v)), axis=1)

        left, right = st.columns([3, 2], gap="large")
        with left:
            st.markdown("**淨值走勢**")
            st.plotly_chart(equity_figure(eq, bh), key="equity")
        with right:
            st.markdown("**績效比較**")
            st.dataframe(compare_txt)

        st.markdown("**進出場位置**")
        st.plotly_chart(ichimoku_figure(ind, fut, chik, view_start=view_start, trades=trades,
                                        show_volume=False, height=520), key="trades_chart")

        st.markdown("**交易明細**")
        tf = bt.trades_frame(trades)
        st.dataframe(tf.style.format({"進場價": "{:,.2f}", "出場價": "{:,.2f}", "報酬率": "{:+.2%}"}),
                     hide_index=True)
        st.download_button("下載交易明細 CSV", tf.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"{code}_trades.csv", mime="text/csv")

    with st.expander("參數穩健度：停損 × 停利熱力圖"):
        st.markdown("固定其他條件，只改變停損與停利，觀察總報酬的分布。"
                    "如果只有單一格特別好、周圍都很差，代表那組參數很可能是過度擬合。")
        sls = [0.03, 0.05, 0.08, 0.10, 0.15, 0.20]
        tps = [0.05, 0.10, 0.15, 0.20, 0.30, 0.40]
        grid = bt.grid_search(view, signals, exit_, costs, sls, tps)
        cur = (sl, tp) if sl in sls and tp in tps else None
        st.plotly_chart(heatmap_figure(grid, cur), key="heatmap")

ui.disclaimer()
