"""대시보드 시작점: streamlit run main.py"""
import streamlit as st

from config import settings
from src.updater import updater

st.set_page_config(page_title="한국 투자자 보유주식 TOP 10", page_icon="📈", layout="wide")
if updater.take_finished():
    st.cache_data.clear()       # 갱신이 끝나면 예전 자료를 버리고 새로 읽습니다.
pages = [
    st.Page("dashboard/overview.py", title="TOP 10 한눈에", icon=":material/leaderboard:", default=True),
    st.Page("dashboard/stock_detail.py", title="종목 분석", icon=":material/candlestick_chart:"),
    st.Page("dashboard/drivers.py", title="변동 요인", icon=":material/hub:"),
    st.Page("dashboard/forecast.py", title="2027년 시나리오", icon=":material/timeline:"),
    st.Page("dashboard/simulator.py", title="투자 시뮬레이션", icon=":material/calculate:"),
    st.Page("dashboard/sources.py", title="데이터 출처", icon=":material/database:"),
    st.Page("dashboard/update.py", title="자료 갱신", icon=":material/refresh:"),
]
if settings.PUBLIC_MODE:
    pages.pop()                 # 방문자가 자료를 바꾸지 못하도록 '자료 갱신' 화면을 뺍니다.
    pages.insert(1, st.Page("dashboard/real_chart.py", title="실제 주가 차트", icon=":material/show_chart:"))
st.navigation(pages).run()
