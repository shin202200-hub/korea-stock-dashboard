from __future__ import annotations

import pandas as pd
import streamlit as st

from config import settings
from dashboard import common
from src.prediction import evaluation, scenarios
from src.visualization import charts


@st.cache_data(ttl=3600, show_spinner="모델을 학습하고 비교하는 중입니다")
def evaluate(symbol: str) -> dict:
    return evaluation.evaluate(common.prices(symbol))


@st.cache_data(ttl=3600, show_spinner="과거 시점에서 범위를 검증하는 중입니다")
def coverage(symbol: str) -> dict:
    return scenarios.coverage_check(common.prices(symbol)["close"])


common.header("2027년 시나리오", settings.MODEL, common.DISCLAIMER)
a, b = st.columns([1, 1])
with a:
    stock = common.pick_stock("forecast_symbol")
with b:
    long_run = st.slider("중립 시나리오의 연 성장률 가정(%)", -10, 20, int(settings.LONG_RUN_RETURN * 100),
                         help="예측값이 아니라 가정입니다. 종목의 과거 추세를 20% 섞어 중립선을 만듭니다.") / 100

prices = common.prices(stock.symbol)
result = evaluate(stock.symbol)
use_forest = result["usable"] and result["forest_passed"]
plan = scenarios.build(prices["close"], long_run=long_run,
                       tilt=result["forest_forecast"] if use_forest else 0.0)
end, last = plan["lines"].iloc[-1], plan["last"]

cards = st.columns(4)
for card, name in zip(cards, ("낙관", "중립", "비관")):
    card.metric(f"{name} · 2027년 말", common.money(end[name], stock.currency),
                f"{end[name] / last - 1:+.0%}", delta_color="off")
cards[3].metric("현재가보다 낮을 확률", f"{plan['loss_probability']:.0%}")
history = prices["close"][prices.index >= settings.ANALYSIS_START]
st.plotly_chart(charts.forecast(history, plan["lines"], stock.currency), width="stretch")
st.caption(f"{plan['from']:%Y-%m-%d} 종가에서 출발한 {settings.N_PATHS:,}개 가상 경로의 하위 15%, 중간, 상위 15% 지점입니다. "
           "세 선은 각 날짜의 순위를 이은 것이라 실제 주가가 이 모양으로 움직인다는 뜻이 아닙니다.")

st.subheader("매수 후보 가격대")
zones = scenarios.buy_zones(common.with_indicators(stock.symbol), plan)
zones = zones.assign(가격대=[f"{common.money(r['하단'], stock.currency)} ~ {common.money(r['상단'], stock.currency)}"
                          for _, r in zones.iterrows()])
percent = st.column_config.NumberColumn(format="percent")
st.dataframe(zones[["구간", "가격대", "현재가 대비", "중립 시나리오 수익률", "계산 근거"]], hide_index=True,
             width="stretch", column_config={"현재가 대비": percent, "중립 시나리오 수익률": percent})
st.caption("정해진 규칙으로 계산한 참고 구간입니다. 개인 사정을 고려한 매수 추천이 아닙니다.")

st.subheader("이 예측을 얼마나 믿을 수 있나")
left, right = st.columns(2)
with left.container(border=True):
    st.markdown("**범위 검증**")
    c = coverage(stock.symbol)
    if c["n"]:
        st.metric("과거 1년 뒤 주가가 범위 안에 든 비율", f"{c['actual']:.0%}")
        if c["actual"] < c["expected"] - 0.1:
            st.warning("실제 주가가 범위를 자주 벗어났습니다. 위 시나리오의 폭을 믿기 어렵습니다.")
        st.caption(f"방법이 맞다면 {c['expected']:.0%} 안팎이어야 합니다. 과거 {c['n']}개 시점에서 같은 방법으로 범위를 만들었습니다. 1년 구간이 서로 겹쳐 실제 표본은 이보다 적습니다.")
    else:
        st.caption("상장 기간이 짧아 검증할 수 없습니다.")
with right.container(border=True):
    st.markdown("**Random Forest와 단순 예측 비교**")
    if not result["usable"]:
        st.caption(result["reason"])
    else:
        gain = result["comparison"]
        if use_forest:
            st.success(f"단순 예측({result['best_baseline']})보다 정확해 첫 20거래일에 반영했습니다.")
        else:
            st.warning(f"단순 예측({result['best_baseline']})보다 낫다는 근거가 없어 시나리오에 쓰지 않았습니다.")
        st.dataframe(result["table"], hide_index=True, width="stretch", column_config={
            "MAE": st.column_config.NumberColumn(format="%.4f"),
            "RMSE": st.column_config.NumberColumn(format="%.4f"), "방향 적중률": percent})
        st.caption(f"20거래일 뒤 로그수익률 예측 오차. 시간 순서대로 학습·시험했고 사이 20거래일은 버렸습니다. "
                   f"오차 개선폭 {gain['gain']:+.4f} (95% 구간 {gain['low']:+.4f} ~ {gain['high']:+.4f}).")
if result["usable"]:
    with st.expander("Random Forest가 많이 본 변수"):
        st.dataframe(pd.DataFrame({"변수": result["importance"].index[::-1],
                                   "중요도": result["importance"].to_numpy()[::-1]}), hide_index=True)
