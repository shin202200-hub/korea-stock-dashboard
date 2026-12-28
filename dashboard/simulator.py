from __future__ import annotations

import pandas as pd
import streamlit as st

from config import settings
from dashboard import common
from src.prediction import scenarios
from src.simulation import investment as inv
from src.visualization import charts

common.header("투자 시뮬레이션", settings.MODEL, common.DISCLAIMER)
stock = common.pick_stock("sim_symbol")
prices = common.prices(stock.symbol)
last = float(prices["close"].iloc[-1])
fx_now = 1.0 if stock.market == "KR" else common.latest_fx()
if fx_now is None:
    st.warning("환율 자료가 없어 임시로 1,400원을 넣었습니다. 아래에서 바꾸세요.")
    fx_now = 1400.0

# 종목마다 가격 단위가 달라 입력칸의 키에 종목을 넣습니다.
key = stock.symbol
digits = 0 if stock.market == "KR" else 2
lowest = 1 if stock.market == "KR" else 0.01
unit = "원" if stock.market == "KR" else "달러"
with st.container(border=True):
    a, b, c = st.columns(3)
    budget = common.money_input(a, "투자금(원)", 10_000_000, "budget", 10_000, 10_000_000_000)
    buy = common.money_input(b, f"1차 매수가({unit})", last, f"buy_{key}", lowest, 100_000_000, digits)
    sell = common.money_input(c, f"목표 매도가({unit})", last * 1.2, f"sell_{key}", lowest, 100_000_000, digits)
    a, b, c = st.columns(3)
    n = a.slider("분할매수 횟수", 1, 10, 3)
    drop = b.slider("다음 매수까지 하락폭(%)", 0.0, 20.0, 5.0, 0.5) / 100
    weighting = c.radio("금액 배분", ["균등", "하락할수록 많이"], horizontal=True)
    with st.expander("환율·수수료·세금"):
        a, b, c = st.columns(3)
        default = inv.Costs.default(stock.market)
        fee = a.number_input("수수료(%, 매수·매도 각각)", 0.0, 1.0, default.fee * 100, 0.005, format="%.3f") / 100
        fx_buy = fx_sell = 1.0
        if stock.market == "US":
            fx_buy = common.money_input(b, "매수 환율(원)", fx_now, "fx_buy", 500, 3000, 1)
            fx_sell = common.money_input(c, "매도 환율(원)", fx_now, "fx_sell", 500, 3000, 1)
            st.caption("양도소득세 22%, 연 250만 원 공제. 다른 해외주식 손익이 있으면 실제 세금은 달라집니다.")
        else:
            st.caption("매도 시 거래세 0.20%(2026년 세율). 대주주 양도세와 배당은 계산하지 않습니다.")
        fractional = st.checkbox("소수점 매수 허용", value=False)
costs = inv.Costs.default(stock.market, fee)
orders = inv.split_orders(budget, buy, n, drop, weighting)

plan_tab, past_tab, future_tab = st.tabs(["손익 계산", "2026년에 해봤다면", "2027년 시나리오에서는"])

with plan_tab:
    filled = inv.fill(orders, fx_buy, fee, not fractional)
    out = inv.settle(filled, sell, fx_sell, costs)
    if out["shares"] == 0:
        st.warning("투자금이 한 주 가격보다 적습니다. 금액을 늘리거나 소수점 매수를 켜세요.")
    else:
        c = st.columns(4)
        c[0].metric("세후 손익", f"{out['profit']:+,.0f}원", f"{out['return']:+.1%}", delta_color="off")
        c[1].metric("평균 매수가", common.money(out["average"], stock.currency))
        c[2].metric("손익분기 매도가", common.money(inv.breakeven(filled, fx_sell, costs), stock.currency))
        c[3].metric("세금", f"{out['tax']:,.0f}원")
        st.caption(f"{n}번의 매수가 모두 체결되고 목표가에 전량 매도한다고 가정했습니다. 실제 투입 {out['invested']:,.0f}원, "
                   f"남는 현금 {budget - out['invested']:,.0f}원.")
        number = st.column_config.NumberColumn(format="localized")
        st.dataframe(filled.round(2), hide_index=True, width="stretch",
                     column_config={k: number for k in filled.columns if k != "회차"})
        table = []
        for change in (-0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3, 0.5):
            r = inv.settle(filled, last * (1 + change), fx_sell, costs)
            table.append({"현재가 대비": change, "매도가": common.money(last * (1 + change), stock.currency),
                          "세후 손익(원)": round(r["profit"]), "수익률": r["return"]})
        st.markdown("**매도가별 손익**")
        percent = st.column_config.NumberColumn(format="percent")
        st.dataframe(pd.DataFrame(table), hide_index=True, width="stretch", column_config={
            "현재가 대비": percent, "수익률": percent, "세후 손익(원)": number})

with past_tab:
    year = common.analysis_period(prices)[lambda d: d.index >= settings.ANALYSIS_START]
    st.caption("2026년 실제 시세에 같은 규칙을 적용합니다. 1차 매수가는 연초 첫 시가 대비 비율로 다시 정합니다.")
    a, b = st.columns(2)
    offset = a.slider("1차 매수가: 연초 시가 대비(%)", -30, 10, 0) / 100
    target = b.slider("목표 수익률: 1차 매수가 대비(%)", 5, 200, 20, 5) / 100
    first = float(year["open"].iloc[0]) * (1 + offset)
    fx = 1.0
    if stock.market == "US":
        fx = common.macro().get("usdkrw", pd.Series(dtype=float)).dropna()
        fx = fx if len(fx) else fx_buy
    replayed = inv.replay(year, inv.split_orders(budget, first, n, drop, weighting),
                          first * (1 + target), fx, costs, not fractional)
    r = replayed["result"]
    c = st.columns(4)
    c[0].metric("세후 손익", f"{r['profit']:+,.0f}원", f"투입액 대비 {r['return']:+.1%}", delta_color="off")
    c[1].metric("투자금 전체 대비", f"{r['profit'] / budget:+.1%}")
    c[2].metric("목표가 도달", "예" if replayed["sold"] else "아니요")
    c[3].metric("체결되지 않은 매수", f"{replayed['unfilled']}회")
    st.plotly_chart(charts.equity(replayed["equity"], replayed["log"], budget), width="stretch")
    if not replayed["sold"]:
        st.caption("목표가에 닿지 않아 2026년 마지막 종가에 모두 판다고 보고 비용과 세금을 뺐습니다.")
    if len(replayed["log"]):
        st.dataframe(replayed["log"].assign(날짜=replayed["log"]["날짜"].dt.date).round(2), hide_index=True, width="stretch",
                     column_config={k: st.column_config.NumberColumn(format="localized") for k in ("가격", "수량")})

with future_tab:
    plan = scenarios.build(prices["close"])
    chance = inv.target_probability(plan["paths"], buy, sell)
    c = st.columns(2)
    c[0].metric("2027년 말까지 1차 매수가에 닿을 확률", f"{chance['buy']:.0%}")
    c[1].metric("매수한 뒤 목표가까지 갈 확률", f"{chance['both']:.0%}")
    rows = []
    for name in ("낙관", "중립", "비관"):
        path = plan["lines"][name]
        bars = pd.DataFrame({k: path for k in ("open", "high", "low", "close")})
        s = inv.replay(bars, orders, sell, fx_sell, costs, not fractional)
        rows.append({"시나리오": name, "2027년 말 주가": common.money(path.iloc[-1], stock.currency),
                     "체결된 매수": f"{n - s['unfilled']} / {n}", "목표가 도달": "예" if s["sold"] else "아니요",
                     "세후 손익(원)": round(s["result"]["profit"]), "투자금 대비": s["result"]["profit"] / budget})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
        "세후 손익(원)": st.column_config.NumberColumn(format="localized"),
        "투자금 대비": st.column_config.NumberColumn(format="percent")})
    st.caption("확률은 가상 경로에서 센 값입니다. 표는 매끈한 시나리오 선을 따라간 결과라 실제보다 체결 횟수가 적게 나올 수 있습니다. "
               "매수·매도 모두 위에서 넣은 매도 환율로 계산합니다.")
