from __future__ import annotations

import streamlit as st

from config import settings
from dashboard import common
from src.visualization import tradingview

HEIGHT = 480

st.title("실제 주가 차트")
st.success("이 화면의 차트는 TradingView가 보여주는 **실제 시세**입니다. 다른 화면의 주가와 분석은 가상 값이므로 서로 비교하지 마세요.")
stocks = [settings.STOCKS[s] for s in common.require_holdings()["symbol"]]

st.subheader("미국 TOP 5")
symbols = [s.symbol for s in stocks if tradingview.symbol_of(s)]
chosen = st.segmented_control("종목", symbols, format_func=lambda s: settings.STOCKS[s].name,
                              default=symbols[0], required=True, key="real_symbol", label_visibility="collapsed")
stock = settings.STOCKS[chosen]
st.iframe(tradingview.chart_html(stock, HEIGHT), height=HEIGHT + 45, alt=f"{stock.name} 실제 주가 차트")
st.caption("시세는 거래소 사정으로 늦게 표시될 수 있습니다. 이 차트에서는 초록이 상승, 빨강이 하락입니다. "
           "가격은 이 사이트에 저장하지 않으며 투자 권유가 아닙니다.")

st.subheader("국내 TOP 5")
st.write("한국거래소 시세는 TradingView가 외부 사이트에 보여줄 수 없어 링크로 연결합니다.")
domestic = [s for s in stocks if s.market == "KR"]
for column, item in zip(st.columns(len(domestic)), domestic):
    column.link_button(item.name, f"https://finance.naver.com/item/main.naver?code={item.code}", width="stretch")
st.caption("누르면 네이버페이 증권이 새 창에서 열립니다.")
