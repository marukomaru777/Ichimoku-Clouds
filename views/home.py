import datetime as dt

import streamlit as st

import ui
from ichimoku import data
from ichimoku.charts import ichimoku_figure
from ichimoku.indicators import IchimokuParams, chikou_line, compute, future_cloud
from ichimoku.signals import tk_cross

P = IchimokuParams()

LINES = [
    {
        "key": "tenkan", "name": "轉換線 Tenkan-sen",
        "formula": r"\mathrm{Tenkan} = \tfrac{1}{2}\left(\max_{9} H + \min_{9} L\right)",
        "body": """
過去 **9 個交易日**的均衡價，三條均衡價中反應最快的一條，代表**短期**的多空平衡位置。式中 max₉ H、min₉ L 為近 9 個交易日的最高價與最低價。

- 價格急漲急跌時，轉換線會最先轉向
- 轉換線走平，代表最近 9 天的高低區間沒有擴大，短線進入整理
""",
    },
    {
        "key": "kijun", "name": "基準線 Kijun-sen",
        "formula": r"\mathrm{Kijun} = \tfrac{1}{2}\left(\max_{26} H + \min_{26} L\right)",
        "body": """
過去 **26 個交易日**的均衡價，代表**中期**趨勢的基準。

- 收盤在基準線之上偏多，之下偏空
- 基準線走平時，價格常被它吸引回來，可視為中期的公允價格
- **轉換線與基準線的交叉**是一目均衡表最常用的進出場訊號：轉換線由下往上穿越為黃金交叉，反之為死亡交叉
""",
    },
    {
        "key": "span_a", "name": "先行帶 A Senkou Span A",
        "formula": r"\mathrm{Span\,A}_{t+26} = \tfrac{1}{2}\left(\mathrm{Tenkan}_t + \mathrm{Kijun}_t\right)",
        "body": """
轉換線與基準線的平均，**畫在 26 個交易日之後**。它是雲的其中一條邊界，反應較快。

因為往前平移，今天看到的雲其實是 26 天前就已經算出來的；圖表右側超出最後一根 K 棒的那段雲，則是根據最近 26 天算出、對**未來**支撐壓力的參考。
""",
    },
    {
        "key": "span_b", "name": "先行帶 B Senkou Span B",
        "formula": r"\mathrm{Span\,B}_{t+26} = \tfrac{1}{2}\left(\max_{52} H + \min_{52} L\right)",
        "body": """
過去 **52 個交易日**的均衡價，同樣畫在 26 天之後。它是變動最慢的一條線，構成雲的另一條邊界。

- 先行帶 A 在 B 之上為**多頭雲**，反之為**空頭雲**
- 本站沿用台股「紅漲綠跌」的慣例：多頭雲為紅色、空頭雲為綠色
- 先行帶 B 常長時間走平，形成明顯的支撐或壓力水平
""",
    },
    {
        "key": "chikou", "name": "遲行線 Chikou Span",
        "formula": r"\mathrm{Chikou}_{t-26} = C_t",
        "body": """
把**今天的收盤價畫在 26 個交易日之前**，用來和當時的價格比較。

- 遲行線在當時的 K 線之上，表示現在的價格比一個多月前強
- 它本身沒有新的資訊，等同於比較「今天收盤」與「26 天前收盤」

**注意**：遲行線在圖上的位置用到了「未來」的價格，不能直接放進回測。本專案的回測與判讀一律改用「今天收盤 vs 26 天前收盤」計算。
""",
    },
]


@st.cache_data(ttl=3600, show_spinner=False)
def sample_data():
    end = dt.date.today() + dt.timedelta(days=1)
    df, _ = data.load("2330", end - dt.timedelta(days=600), end, market="twse")
    if df.empty:
        return data.demo_prices(), "示意資料（目前無法連線取得台積電股價）"
    return df, "台積電（2330）近一年日 K"


st.title("一目均衡表")
st.markdown(
    "一目均衡表（Ichimoku Kinko Hyo）由日本記者細田悟一於 1930 年代開發、1969 年正式發表。"
    "名稱的意思是「一眼看出市場的均衡狀態」：它把趨勢方向、動能、支撐與壓力整合在同一張圖上，"
    "不需要再疊加其他指標。"
)

c1, c2, c3 = st.columns(3)
with c1.container(border=True):
    st.markdown("**均衡價，而不是平均價**")
    st.markdown("每條線都是一段期間內「最高價與最低價的中點」，代表多空雙方在這段期間的平衡位置，"
                "比收盤價的移動平均更能反映價格區間。")
with c2.container(border=True):
    st.markdown("**三個週期：9、26、52**")
    st.markdown("約對應一週半、一個月、兩個月（以早年日本一週交易六天計算）。"
                "比較短、中、長期的均衡價，就能看出趨勢的方向與強弱。")
with c3.container(border=True):
    st.markdown("**時間位移：往前與往後各 26 天**")
    st.markdown("先行帶畫在未來 26 天，提供對未來支撐壓力的參考；"
                "遲行線畫在過去 26 天，用來與當時的價格比較。")

# ---------------------------------------------------------------- 五條線
st.header("五條線")
df, sample_label = sample_data()
ind = compute(df, P)
fut = future_cloud(ind, P)
chik = chikou_line(ind, P)
view_start = ind.index[-1] - dt.timedelta(days=365)
st.caption(f"範例：{sample_label}。切換分頁會加粗對應的線。")

for tab, line in zip(st.tabs([l["name"] for l in LINES]), LINES):
    with tab:
        left, right = st.columns([1, 1], gap="large")
        with left:
            st.latex(line["formula"])
            st.markdown(line["body"])
        with right:
            fig = ichimoku_figure(ind, fut, chik, view_start=view_start, highlight=line["key"],
                                  show_volume=False, height=440)
            st.plotly_chart(fig, key=f"home_{line['key']}")

# ---------------------------------------------------------------- 判讀
st.header("如何判讀")
st.markdown("""
| 判讀項目 | 偏多 | 偏空 | 意義 |
|---|---|---|---|
| 價格與雲 | 收盤在雲上方 | 收盤在雲下方 | 長期趨勢方向；在雲中代表盤整、方向不明 |
| 轉換線與基準線 | 轉換線在基準線上方 | 轉換線在基準線下方 | 短中期動能；交叉代表動能轉折 |
| 遲行線 | 收盤高於 26 天前 | 收盤低於 26 天前 | 確認趨勢是否延續 |
| 未來 26 天的雲 | 先行帶 A > B（多頭雲） | 先行帶 A < B（空頭雲） | 未來的支撐壓力；雲越厚越難突破 |
""")

left, right = st.columns(2, gap="large")
with left:
    st.subheader("三役好轉與三役逆轉")
    st.markdown("""
前三項判讀同時偏多稱為**三役好轉**，同時偏空稱為**三役逆轉**，是一目均衡表中最具代表性的趨勢確認型態。
三項條件分別來自不同時間尺度（價格與雲、短中期均衡價、一個多月前的價格），同時成立時，趨勢較不容易是短期雜訊。
""")
with right:
    st.subheader("交叉訊號的強弱")
    st.markdown("""
同樣是轉換線與基準線的交叉，發生的位置決定訊號強度：

| 交叉位置 | 黃金交叉 | 死亡交叉 |
|---|---|---|
| 雲上方 | 強 | 弱 |
| 雲中 | 中 | 中 |
| 雲下方 | 弱 | 強 |

順著雲的方向的交叉較可靠；逆著雲的交叉常是反彈或回檔，而非趨勢反轉。
""")

# 範例：最近的交叉點
with st.expander("在範例圖上標出所有交叉點"):
    fig = ichimoku_figure(ind, fut, chik, view_start=view_start, crosses=tk_cross(ind), height=560)
    st.plotly_chart(fig, key="home_crosses")

st.header("限制")
st.markdown("""
- **落後性**：所有線都由過去的價格計算，訊號必然晚於轉折點。
- **盤整市場失效**：價格在雲中來回時，轉換線與基準線會頻繁交叉，產生大量假訊號。
- **參數來自早年市場**：9 / 26 / 52 是以一週交易六天設計的。多數人仍沿用原始參數，本工具允許自行調整。
- **它描述的是趨勢狀態，不是預測**：適合用來判斷「目前的趨勢是否成立」，而不是猜測轉折點。
""")

st.page_link("views/analyze.py", label="前往個股分析與回測", icon=":material/arrow_forward:")
ui.disclaimer()
