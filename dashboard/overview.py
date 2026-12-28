from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from config import settings
from dashboard import common
from src.analysis import returns
from src.data_collection.holdings import LATEST, SETTLEMENT
from src.visualization import charts

common.header("한국 투자자 보유주식 TOP 10",
              note="미국은 보관금액 집계, 국내는 소액주주 보유금액 추정입니다. 두 순위의 금액은 뜻이 달라 서로 비교할 수 없습니다.")
holdings = common.require_holdings()

for column, market, title, scale, unit in zip(
        st.columns(2), ("US", "KR"), ("미국 주식 TOP 5", "국내 주식 TOP 5"), (1e8, 1e12),
        ("억 달러", "조 원")):
    part = holdings[holdings["market"] == market]
    with column.container(border=True):
        st.subheader(title)
        if part.empty:
            st.info("아직 확정되지 않았습니다. '데이터 출처' 화면에서 이유를 확인하세요.")
            continue
        runner_up = pd.DataFrame()
        when = f"기준일 {part.iloc[0]['as_of']}"
        if market == "KR" and not settings.PUBLIC_MODE:     # 가상 시세로는 순위를 다시 매기지 않습니다.
            ranked = {b: common.kr_ranking(b, settings.TOP_N + 1) for b in (SETTLEMENT, LATEST)}
            if all(len(r) for r in ranked.values()):
                labels = {b: f"{pd.Timestamp(r['as_of'].iloc[0]):%m월 %d일} 주가" + (" (최신)" if b == LATEST else "")
                          for b, r in ranked.items()}
                # 다른 화면에 다녀와도 선택이 남도록 위젯 키와 따로 보관합니다.
                basis = st.segmented_control(
                    "주가 기준", list(labels), format_func=labels.get, key="kr_basis_widget",
                    default=st.session_state.get("kr_basis", SETTLEMENT)) or SETTLEMENT
                st.session_state["kr_basis"] = basis
                part, runner_up = ranked[basis].head(settings.TOP_N), ranked[basis].iloc[settings.TOP_N:]
                shares_date = json.loads(part.iloc[0]["detail"])["shares_as_of"]
                when = f"주식 수 {shares_date} · 주가 {part.iloc[0]['as_of']}"
                holdings = pd.concat([holdings[holdings["market"] != "KR"], part], ignore_index=True)
        first = part.iloc[0]
        st.caption(f"{common.badge(first['kind'])}  {when} · 단위 {unit}")
        st.plotly_chart(charts.ranking(part.assign(value=part["value"] / scale), unit),
                        width="stretch", config={"displayModeBar": False})
        dataset = "미국 TOP 5 (SEIBro)" if market == "US" else "국내 TOP 5 (DART)"
        st.caption(f"출처: {first['source']} · 수집 {common.collected_at(dataset)}")
        if len(runner_up):
            sixth = runner_up.iloc[0]
            st.caption(f"6위는 {sixth['name']} {sixth['value'] / scale:,.1f}조 원입니다. "
                       + ("주식 수는 결산일 자료 그대로이고 주가만 최신입니다." if first["as_of"] != shares_date else ""))
        if market == "KR":
            detail = pd.DataFrame([json.loads(d) for d in part["detail"]])
            with st.expander("산출 근거와 한계"):
                st.write(f"소액주주 보유주식 수 × {'결산일' if settings.PUBLIC_MODE else '선택한 날'}의 종가입니다. 전체 개인투자자의 보유금액이 "
                         f"아니며, 대형주 후보 {detail['universe'].iloc[0]}개 안에서 보통주 기준으로 매긴 순위입니다. "
                         "우선주는 넣지 않았고, 주가가 크게 움직이면 순위도 달라집니다.")
                table = pd.DataFrame({
                    "종목": part["name"].to_numpy(), "소액주주 수": detail["holders"],
                    "보유주식 수": detail["shares"], "보유비율(%)": detail["rate"],
                    "결산일 종가(원)": detail.get("close"),
                    "최신 종가(원)": detail.get("latest_close"),
                    "결산일 기준(조 원)": detail.get("settlement_value", pd.Series(dtype=float)) / 1e12,
                    "최신 기준(조 원)": detail.get("latest_value", pd.Series(dtype=float)) / 1e12,
                    "보고서": detail["report"], "비고": detail.get("note")})
                st.dataframe(table.dropna(axis=1, how="all") if settings.PUBLIC_MODE else table, hide_index=True, width="stretch", column_config={
                        "소액주주 수": st.column_config.NumberColumn(format="localized"),
                        "보유주식 수": st.column_config.NumberColumn(format="localized"),
                        "결산일 종가(원)": st.column_config.NumberColumn(format="localized"),
                        "최신 종가(원)": st.column_config.NumberColumn(format="localized"),
                        "결산일 기준(조 원)": st.column_config.NumberColumn(format="%.1f"),
                        "최신 기준(조 원)": st.column_config.NumberColumn(format="%.1f")})

st.subheader("2026년 성과" + (" (가상 시세)" if settings.PUBLIC_MODE else ""))
fx = common.macro().get("usdkrw", pd.Series(dtype=float)).dropna()
rows, lines = [], {"US": {}, "KR": {}}
for item in holdings.itertuples():
    close = common.analysis_period(common.prices(item.symbol))["close"]
    summary = returns.period_summary(close, settings.ANALYSIS_START)
    if not summary:
        continue
    lines[item.market][item.name] = returns.rebase(close, settings.ANALYSIS_START)
    in_krw = summary["return"]
    if item.market == "US":
        in_krw = (returns.period_summary(returns.to_krw(close, fx), settings.ANALYSIS_START)["return"]
                  if len(fx) else None)
    rows.append({"시장": "미국" if item.market == "US" else "국내", "종목": item.name,
                 "종가": common.money(summary["last"], settings.STOCKS[item.symbol].currency),
                 "연초 이후": summary["return"], "원화 환산": in_krw,
                 "최대 낙폭": summary["max_drawdown"], "연 변동성": summary["volatility"],
                 "종가 날짜": summary["last_date"].date()})
percent = st.column_config.NumberColumn(format="percent")
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
             column_config={k: percent for k in ("연초 이후", "원화 환산", "최대 낙폭", "연 변동성")})
st.caption(f"{common.badge(settings.MARKET)}  2025년 마지막 종가 대비, 2026년 12월 31일까지."
           + ("" if settings.PUBLIC_MODE else " 분할·배당 조정 여부는 '데이터 출처' 화면 참고."))

for tab, market in zip(st.tabs(["미국", "국내"]), ("US", "KR")):
    with tab:
        if lines[market]:
            st.caption("2025년 마지막 종가 = 100")
            st.plotly_chart(charts.compare(lines[market]), width="stretch")
