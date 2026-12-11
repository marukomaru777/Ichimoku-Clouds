import streamlit as st

st.set_page_config(page_title="Ichimoku Clouds｜一目均衡表", layout="wide")

pages = st.navigation([
    st.Page("views/home.py", title="一目均衡表的邏輯", icon=":material/menu_book:", default=True),
    st.Page("views/analyze.py", title="個股分析與回測", icon=":material/query_stats:"),
])
pages.run()
