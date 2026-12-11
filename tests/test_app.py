"""以 Streamlit AppTest 跑完整頁面（不連網，股價以模擬資料代替）"""
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from ichimoku import data  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    stocks = pd.DataFrame({"stock_id": ["2330", "6488"], "stock_name": ["台積電", "環球晶"],
                           "market": ["twse", "tpex"], "industry": ["半導體業", "半導體業"]})
    monkeypatch.setattr(data, "fetch_stock_list", lambda timeout=10: stocks)

    def fake_load(code, start, end, market=None, adjusted=False):
        df = data.demo_prices(n=1500, start="2021-01-04")
        return df.loc[pd.Timestamp(start):], f"Yahoo Finance（{code}.TW）"

    monkeypatch.setattr(data, "load", fake_load)


def run_page(page):
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.switch_page(page)
    at.run()
    assert not at.exception, at.exception
    return at


def test_home():
    at = run_page("views/home.py")
    assert at.title[0].value == "一目均衡表"


def test_analyze_default():
    at = run_page("views/analyze.py")
    assert not at.error
    assert len(at.metric) >= 5


def test_analyze_with_short_and_chikou():
    at = run_page("views/analyze.py")
    for cb in at.checkbox:
        if cb.label.startswith(("允許放空", "遲行線確認")):
            cb.check()
    at.run()
    assert not at.exception, at.exception
