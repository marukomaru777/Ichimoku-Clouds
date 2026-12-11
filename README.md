# Ichimoku Clouds

以一目均衡表（Ichimoku Kinko Hyo）分析台股走勢的互動式工具。輸入上市櫃股票代號，即可檢視一目均衡表圖表、目前的趨勢判讀、歷史交叉訊號的事後表現，並以可調參數回測轉換線與基準線的交叉策略。

線上版本：<https://ichimoku-clouds.streamlit.app>

本專案的重點不在追求漂亮的回測報酬，而在於**正確地計算指標、避免未來資料洩漏，並如實呈現策略與「買進持有」相比的表現**。

## 功能

**一目均衡表的邏輯（首頁）**
- 五條線的定義、公式與意義，搭配實際股價圖逐一標示
- 判讀方式：價格與雲、轉換線與基準線、遲行線、未來雲
- 三役好轉與三役逆轉，以及交叉訊號依位置區分的強弱分級
- 指標的適用情境與限制

**個股分析與回測**
- 依代號或名稱搜尋上市櫃股票與 ETF，自動判斷上市（`.TW`）或上櫃（`.TWO`）
- K 線、五條線、雲（含未來 26 個交易日）、成交量，配色採台股紅漲綠跌慣例
- 目前狀態判讀：四項條件逐一列出偏多或偏空的依據，並判斷是否為三役好轉或逆轉
- 歷史交叉統計：期間內每次交叉後 5、20、60 個交易日的實際報酬，依交叉類型與強弱分組
- 策略回測，可調整：
  - 指標週期（預設 9 / 26 / 52）
  - 進場條件：基準線同側、雲外側、遲行線確認、是否允許放空
  - 出場條件：最低持倉天數、停損、停利、反向交叉出場
  - 交易成本：券商手續費折數、證交稅
  - 原始股價或還原股價
- 回測結果：與買進持有比較的總報酬、年化報酬、最大回撤、夏普值、勝率；淨值曲線；進出場位置；交易明細（可匯出 CSV）
- 參數穩健度：停損與停利的總報酬熱力圖，用來辨識過度擬合

## 快速開始

需求：Python 3.10 以上。

```bash
git clone <repo-url> && cd Ichimoku-Clouds
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

瀏覽器會自動開啟 `http://localhost:8501`。

## 專案結構

```
.
├── app.py                 Streamlit 進入點與頁面路由
├── ui.py                  Streamlit 快取與共用元件
├── views/
│   ├── home.py            首頁：一目均衡表的邏輯
│   └── analyze.py         個股分析與回測
├── ichimoku/              核心邏輯，不依賴 Streamlit，可獨立使用與測試
│   ├── indicators.py      指標計算
│   ├── signals.py         交叉訊號、強弱分級、目前狀態判讀
│   ├── backtest.py        回測引擎與績效指標
│   ├── charts.py          Plotly 圖表
│   └── data.py            股票清單與股價下載
├── tests/                 單元測試與頁面測試
└── main.py                最初的研究原型（保留作為紀錄，見下方說明）
```

`ichimoku/` 與介面層分離，核心邏輯可以直接在 notebook 或其他程式中使用：

```python
from ichimoku import backtest as bt
from ichimoku.data import load
from ichimoku.indicators import compute

df, symbol = load("2330", "2018-01-01", "2024-12-31")
ind = compute(df)
trades = bt.run(ind, bt.entry_signals(ind), bt.ExitRules(min_hold=3, stop_loss=0.08, take_profit=0.15))
print(bt.performance(bt.equity_curve(ind, trades), trades))
```

## 方法說明

### 指標定義

令 `H`、`L`、`C` 為最高價、最低價、收盤價，`mid(n)` 為過去 n 個交易日最高價與最低價的中點。

| 指標 | 計算 | 繪製位置 |
|---|---|---|
| 轉換線 | `mid(9)` | 當日 |
| 基準線 | `mid(26)` | 當日 |
| 先行帶 A | `(轉換線 + 基準線) / 2` | 往後 26 日 |
| 先行帶 B | `mid(52)` | 往後 26 日 |
| 遲行線 | `C` | 往前 26 日 |

實作上同時保留兩種先行帶欄位：`span_a_raw` / `span_b_raw` 為當日計算值，用於繪製未來的雲；`span_a` / `span_b` 為平移後、對齊到當日 K 棒的雲，用於判讀與回測。

### 回測假設

- **無未來資料**：訊號以第 t 日收盤後可得的資訊判斷，於第 t+1 日開盤成交。遲行線在圖上的位置使用了未來價格，因此回測與判讀一律改用「第 t 日收盤與第 t−26 日收盤」比較。
- **單一部位**：同一時間最多持有一個部位，持倉期間出現的新訊號會被忽略。
- **出場**：持有滿最低持倉天數後，每日收盤檢查停利、停損與反向交叉，任一成立即於隔日開盤出場。期末仍持有的部位以最後一日開盤價平倉。
- **交易成本**：手續費 0.1425%（可設定折數，買賣各收一次），證交稅 0.3%（賣出時收取）。放空的融券費用與借券限制未納入。
- **基準**：買進持有自期間第一日開盤買進，持有至最後一日，同樣扣除交易成本。
- **淨值計算**：持倉期間以收盤價計算未實現損益，年化以每年 252 個交易日計。

### 參數最佳化的注意事項

在同一段資料上搜尋大量參數組合並挑選最佳值，結果幾乎必然過度擬合。介面中的熱力圖用來觀察參數附近的報酬分布：若僅有單一組合表現突出、相鄰組合明顯較差，該組參數不應被視為有效。較嚴謹的做法是將資料切分為訓練期與測試期，或採用 walk-forward 驗證（見 Roadmap）。

## 資料來源

| 資料 | 來源 | 說明 |
|---|---|---|
| 日 K 線（主要） | [Yahoo Finance](https://finance.yahoo.com/)（透過 `yfinance`） | 快取 1 小時 |
| 日 K 線（備援） | [FinMind](https://finmindtrade.com/) `TaiwanStockPrice` | Yahoo 無法取得時使用，僅提供原始股價 |
| 上市櫃股票清單 | [FinMind](https://finmindtrade.com/) `TaiwanStockInfo` | 快取 1 天；無法取得時改為直接輸入代號 |

`yfinance` 為非官方套件，Yahoo 端的變動或雲端主機的請求頻率限制，都可能導致暫時無法下載，因此加入 FinMind 作為備援。FinMind 未登入時有請求次數限制。

原始股價在除權息日會出現跳空，若要回測包含股利的報酬，請開啟「使用還原股價」（僅 Yahoo Finance 提供）。

## 部署

線上版本部署於 [Streamlit Community Cloud](https://streamlit.io/cloud)，推送至 `master` 後會自動重新部署。

首次部署：

1. 以 GitHub 帳號登入 <https://share.streamlit.io>
2. 選擇 **Create app**，填入：
   - Repository：`marukomaru777/Ichimoku-Clouds`
   - Branch：`master`
   - Main file path：`app.py`
   - App URL：`ichimoku-clouds`（若已被使用，請改用其他名稱並同步更新本文件開頭的連結）
3. 在 **Advanced settings** 選擇 Python 3.12，按下 **Deploy**

套件依 `requirements.txt` 安裝，主題設定位於 `.streamlit/config.toml`。閒置一段時間的 app 會進入休眠，再次開啟時需要約半分鐘喚醒。

GitHub Pages 僅能託管靜態檔案，無法執行 Python，且瀏覽器端的跨來源限制會阻擋直接向 Yahoo Finance 取得股價，因此不採用。

## 測試

```bash
pip install -r requirements-dev.txt
pytest
```

- `tests/test_core.py`：指標數值與平移、交叉偵測、交易成本、停損與最低持倉日的出場時點、部位不重疊、淨值與交易報酬一致性
- `tests/test_app.py`：以 Streamlit `AppTest` 執行兩個頁面，股價以模擬資料替代，不需網路

## 關於 main.py

`main.py` 是本專案最初的研究原型，用於搜尋台積電 2018–2020 年的最佳最低持倉日、停損與停利。檢查後發現下列問題，因此以 `ichimoku/` 重新實作，原檔保留作為紀錄：

- 最低價的滾動計算誤用 `max()`，導致轉換線、基準線與先行帶 B 皆錯誤
- 平移邏輯有誤：轉換線被平移 43 日、基準線被轉換線覆蓋、先行帶 A 平移 52 日
- 以 chained assignment 修改欄位，在 pandas Copy-on-Write 下不會生效
- 多單的正常出場條件恆為假；多單停利以轉換線而非收盤價判斷；空單報酬正負號相反
- 未出場的交易被直接捨棄，且未計交易成本

## Roadmap

- [ ] Walk-forward 參數驗證
- [ ] 多檔股票批次回測（如台灣 50 成分股），統計策略在不同標的上的勝率分布
- [ ] 每日收盤後自動掃描訊號並推播（GitHub Actions + Telegram / Discord）
- [ ] 台股交易日曆，取代以週一至週五估算的未來日期

## 免責聲明

本專案僅供學習與研究用途，不構成任何投資建議。歷史回測結果不代表未來績效，任何投資決策請自行判斷並承擔風險。
