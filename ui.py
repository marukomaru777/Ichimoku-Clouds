"""Streamlit 與資料層之間的薄封裝：快取與共用元件"""
import pandas as pd
import streamlit as st

from ichimoku import data

STATE_LABEL = {1: ":red[偏多]", 0: ":gray[中性]", -1: ":green[偏空]"}


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def stock_list() -> pd.DataFrame | None:
    return data.fetch_stock_list()


@st.cache_data(ttl=3600, show_spinner=False)
def prices(code: str, start, end, market: str | None, adjusted: bool) -> tuple[pd.DataFrame, str]:
    return data.load(code, start, end, market=market, adjusted=adjusted)


def disclaimer() -> None:
    st.caption("本工具僅供學習與研究使用，不構成任何投資建議。歷史回測結果不代表未來績效。"
               "資料來源：Yahoo Finance、FinMind。")
