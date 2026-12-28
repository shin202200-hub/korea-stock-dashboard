from __future__ import annotations

import pandas as pd
import streamlit as st

from config import settings
from dashboard import common
from src.analysis import factors
from src.visualization import charts

common.header("변동 요인", settings.MARKET, "주가와 거래량·금리·환율·실적의 관계입니다. 상관은 원인을 뜻하지 않습니다.")
stock = common.pick_stock("driver_symbol")
all_prices = common.prices(stock.symbol)
prices, macro = common.analysis_period(all_prices), common.analysis_period(common.macro())

frame = factors.factor_frame(prices, macro, stock.market)
corr = factors.correlations(frame, settings.ANALYSIS_START)
with st.container(border=True):
    st.subheader("하루 수익률과의 상관계수")
    if corr.empty:
        st.info("비교할 자료가 부족합니다.")
    else:
        st.plotly_chart(charts.correlation(corr), width="stretch", config={"displayModeBar": False})
        st.caption("2026년 일간 변화 기준. 선은 95% 신뢰구간이며, 0을 걸치면 관계가 뚜렷하지 않다고 보고 회색으로 표시합니다."
                   + (" 미국 금리는 한국 장이 열릴 때 알 수 있는 전날 값을 썼습니다." if stock.market == "KR" else ""))
        st.dataframe(corr, hide_index=True, width="stretch", column_config={
            c: st.column_config.NumberColumn(format="%.2f") for c in ("상관계수", "하한", "상한")})

if len(macro):
    since = macro[macro.index >= settings.ANALYSIS_START]
    st.subheader("금리와 환율")
    items = [("us10y", "미국 10년물 금리(%)", False), ("fed_funds", "연준 목표금리 상단(%)", True),
             ("usdkrw", "원/달러 환율(원)", False)]
    for column, (name, label, step) in zip(st.columns(3), items):
        with column.container(border=True):
            st.markdown(f"**{label}**")
            series = since[name].dropna() if name in since else pd.Series(dtype=float)
            if series.empty:
                st.caption("수집된 자료가 없습니다.")
                continue
            st.plotly_chart(charts.line(series, step=step), width="stretch",
                            config={"displayModeBar": False})
            st.caption(f"최신 {series.index[-1]:%Y-%m-%d}")
    changes = factors.rate_changes(macro, settings.ANALYSIS_START)
    if len(changes):
        close = prices["close"]
        reaction = [close.pct_change()[close.index >= d].iloc[0] if (close.index >= d).any() else None
                    for d in changes.index]
        st.dataframe(pd.DataFrame({"목표금리 적용일": changes.index.date, "상단(%)": changes["value"].to_numpy(),
                                   "변화(%p)": changes["change"].to_numpy(), f"{stock.name} 당일 등락": reaction}),
                     hide_index=True, width="stretch", column_config={
                         f"{stock.name} 당일 등락": st.column_config.NumberColumn(format="percent")})

st.subheader("분기 실적")
earnings = factors.earnings_trend(common.table("earnings", stock.symbol))
if earnings.empty:
    st.info("수집된 실적이 없습니다.")
else:
    scale, unit = (1e12, "조 원") if stock.market == "KR" else (1e9, "10억 달러")
    st.caption(f"단위 {unit} · {earnings['source'].iloc[0]} · 최근 분기 {earnings['period'].iloc[-1]}")
    st.plotly_chart(charts.earnings(earnings, scale), width="stretch")
    st.dataframe(pd.DataFrame({"분기 말": earnings["period"], "영업이익률": earnings["operating_margin"],
                               "매출 전분기 대비": earnings["revenue_qoq"], "순이익 전분기 대비": earnings["net_income_qoq"],
                               "분기 중 주가 등락": factors.quarter_returns(all_prices["close"], earnings["period"])}),
                 hide_index=True, width="stretch", column_config={
                     c: st.column_config.NumberColumn(format="percent")
                     for c in ("영업이익률", "매출 전분기 대비", "순이익 전분기 대비", "분기 중 주가 등락")})
    st.caption("주가 등락은 그 분기 석 달 동안의 변화입니다. 실적은 분기가 끝난 뒤 발표되므로 발표에 대한 반응과는 다릅니다.")

if stock.market == "KR":
    st.subheader("개인 순매수 거래대금")
    flows = common.table("flows", stock.symbol)
    if flows.empty:
        st.info("KRX 자료를 아직 가져오지 않았습니다. 방법은 '데이터 출처' 화면에 있습니다.")
    else:
        s = common.analysis_period(flows.assign(date=pd.to_datetime(flows["date"])).set_index("date")["individual_net"].sort_index()) / 1e8
        st.caption(f"{common.badge(settings.OFFICIAL)}  단위 억 원 · KRX. 사고판 금액의 차이이며 보유금액이 아닙니다.")
        st.plotly_chart(charts.signed_bars(s[s.index >= settings.ANALYSIS_START]), width="stretch")
