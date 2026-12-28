from __future__ import annotations

import pandas as pd
import streamlit as st

from config import settings
from dashboard import common
from src import storage
from src.analysis import returns, volatility
from src.visualization import charts


def show_related(stock: settings.Stock, day: str) -> None:
    """그날 전후의 뉴스와 공시."""
    if settings.PUBLIC_MODE:
        st.info("가상 시세의 급등·급락일이라 실제 뉴스와 공시를 연결하지 않았습니다. "
                "내 컴퓨터에서 실제 자료로 실행하면 이 자리에 그날 전후의 뉴스와 DART 공시가 나옵니다.")
        return
    news = common.table("news", stock.symbol)
    news = news[news["event_date"] == day]
    failed = storage.read("status", "WHERE dataset = ? AND ok = 0", (f"공시 {stock.name}",))
    no_filing = ("공시를 아직 수집하지 못했습니다: " + failed["message"].iloc[0] if len(failed)
                 else "이 날짜 앞뒤 이틀에 공시가 없습니다.")
    for column, kind, empty in zip(st.columns(2), ("뉴스", "공시"),
                                   ("이 날짜에 수집된 뉴스가 없습니다.", no_filing)):
        with column.container(border=True):
            st.markdown(f"**{kind}**")
            part = news[news["kind"] == kind].sort_values("published")
            # 임원 한 명마다 한 건씩 나와 하루 수백 건이 되기도 하므로 건수만 알립니다.
            routine = part["title"].str.contains("소유상황보고서")
            if routine.any():
                st.caption(f"임원·주요주주 소유상황보고서 {routine.sum()}건은 목록에서 뺐습니다.")
                part, empty = part[~routine], "그 밖의 공시는 없습니다."
            if part.empty:
                st.caption(empty)
            for n in part.itertuples():
                title = n.title.replace("[", "(").replace("]", ")")
                st.markdown(f"[{title}]({n.link})  \n:gray[{n.publisher} · {n.published}]")
    st.caption("날짜가 가까운 기사와 공시를 모은 것으로, 주가 변동의 원인으로 확인된 것은 아닙니다.")


common.header("종목 분석", settings.MARKET, "차트의 ▲▼ 를 클릭하면 그날의 정보가 나옵니다.")
left, right = st.columns([1, 2])
with left:
    stock = common.pick_stock("detail_symbol")
with right:
    averages = st.multiselect("이동평균선", [20, 60, 120, 200], default=[20, 60],
                              format_func=lambda n: f"{n}일")

full = common.analysis_period(common.with_indicators(stock.symbol))
view = full[full.index >= settings.ANALYSIS_START]
if view.empty:
    st.warning("2026년 시세가 없습니다.")
    st.stop()
summary = returns.period_summary(full["close"], settings.ANALYSIS_START)
cards = st.columns(4)
cards[0].metric(f"종가 ({summary['last_date']:%m월 %d일})", common.money(summary["last"], stock.currency),
                f"{summary['return']:+.1%} 연초 이후", delta_color="off")
cards[1].metric("최대 낙폭", f"{summary['max_drawdown']:.1%}")
cards[2].metric("연 변동성", f"{summary['volatility']:.1%}")
cards[3].metric("RSI (14일)", f"{view['rsi14'].iloc[-1]:.0f}")

with st.expander("급등·급락 기준 바꾸기"):
    a, b = st.columns(2)
    z = a.slider("평소 변동성의 몇 배", 1.5, 4.0, settings.EVENT_Z, 0.1)
    minimum = b.slider("최소 등락률(%)", 1, 10, int(settings.EVENT_MIN_RETURN * 100)) / 100
events = volatility.daily_shocks(full, settings.ANALYSIS_START, z, minimum)

state = st.plotly_chart(charts.price(view, events, stock.currency, averages), width="stretch",
                        on_select="rerun", selection_mode="points",
                        key=f"price_{stock.symbol}_{z}_{minimum}")

st.subheader("급등·급락 원인 찾아보기")
if events.empty:
    st.info("이 기준에 맞는 급등·급락이 없습니다.")
else:
    days = [d.strftime("%Y-%m-%d") for d in events.index[::-1]]
    clicked = [str(p["x"])[:10] for p in state.selection.points if str(p.get("x", ""))[:10] in days]
    picker = f"event_{stock.symbol}"
    if clicked and st.session_state.get("last_click") != (stock.symbol, clicked[0]):
        st.session_state["last_click"] = (stock.symbol, clicked[0])
        st.session_state[picker] = clicked[0]
    if st.session_state.get(picker) not in days:
        st.session_state.pop(picker, None)
    labels = {d: f"{d}  {events.loc[d, 'kind']} {events.loc[d, 'return']:+.1%}" for d in days}
    day = st.selectbox("날짜", days, key=picker, format_func=labels.get)
    row = events.loc[day]
    c = st.columns(3)
    c[0].metric(row["kind"], f"{row['return']:+.1%}")
    c[1].metric("평소 변동성 대비", f"{abs(row['z']):.1f}배")
    c[2].metric("20일 평균 거래량 대비", f"{row['volume_ratio']:.1f}배")
    show_related(stock, day)

with st.expander("RSI·MACD", expanded=True):
    st.plotly_chart(charts.oscillators(view), width="stretch")

with st.expander("하루 수익률 분포"):
    daily, stats = returns.distribution(full["close"], settings.ANALYSIS_START)
    st.plotly_chart(charts.histogram(daily), width="stretch", config={"displayModeBar": False})
    c = st.columns(5)
    for column, (name, value) in zip(c, stats.items()):
        column.metric(name, f"{value:.2f}" if name in ("왜도", "첨도") else f"{value:.2%}")
    st.caption("표준편차가 클수록 하루 변동이 크고, 첨도가 0보다 클수록 아주 크게 움직인 날이 정규분포보다 잦습니다.")

with st.expander("상승·하락 구간"):
    threshold = volatility.swing_threshold(full["close"])
    s = volatility.swings(view["close"], threshold)
    st.caption(f"{threshold:.0%} 이상 되돌릴 때마다 구간을 나눴습니다. 지나고 나서야 정해지는 사후 분류이고 마지막 구간은 진행 중입니다.")
    st.dataframe(pd.DataFrame({"구분": s["kind"], "시작": s["start"].dt.date, "끝": s["end"].dt.date,
                               "등락률": s["return"], "진행 중": s["ongoing"]}), hide_index=True,
                 width="stretch", column_config={"등락률": st.column_config.NumberColumn(format="percent")})
