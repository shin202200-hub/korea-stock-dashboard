from __future__ import annotations

import pandas as pd
import streamlit as st

from config import settings
from dashboard import common
from src import storage
from src.data_processing.cleaning import quality_report

common.header("데이터 출처와 품질")
st.markdown(f"""
- {common.badge(settings.OFFICIAL)} 기관이 직접 집계한 자료
- {common.badge(settings.ESTIMATE)} 공식 자료에 산식을 적용한 추정치
- {common.badge(settings.MODEL)} 과거 데이터로 만든 예측과 시뮬레이션
- {common.badge(settings.MARKET)} {"난수로 만든 시세·환율·금리·실적" if settings.PUBLIC_MODE else "시세·환율·금리처럼 가공 전 자료"}
""")
holdings = common.load_holdings()
if len(holdings):
    st.subheader("종목별 시세 점검")
    rows = []
    for symbol in common.all_symbols():
        df = common.prices(symbol)
        source = df["source"].iloc[-1] if len(df) else "-"
        rows.append({"종목": settings.STOCKS[symbol].name, **quality_report(df), "출처": source})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    if not settings.PUBLIC_MODE:
        st.caption("Yahoo Finance 시세는 분할·배당을, 네이버 금융 시세는 분할만 조정한 값입니다.")
st.subheader("수집 기록")
status = storage.read("status", "ORDER BY ok, dataset")
if status.empty:
    st.info("아직 수집한 기록이 없습니다.")
else:
    st.dataframe(pd.DataFrame({"자료": status["dataset"],
                               "상태": status["ok"].map({1: "정상", 0: "일부 또는 전체 실패"}),
                               "건수": status["rows"], "기준일": status["as_of"], "메모": status["message"],
                               "수집 시각(UTC)": status["collected_at"]}), hide_index=True, width="stretch",
                 column_config={"건수": st.column_config.NumberColumn(format="localized")})
if settings.PUBLIC_MODE:
    st.subheader("공개용에서 뺀 자료")
    st.markdown("""
- 시세·환율·실적(Yahoo Finance, 네이버 금융), 금리(FRED), 뉴스(Google 뉴스)는 재배포가 금지되었거나 허락을 확인하지 못해 넣지 않았습니다.
- 순위 자료의 출처는 한국예탁결제원 SEIBro와 금융감독원 Open DART입니다. 두 기관이 이 화면을 보증하지 않습니다.
- '실제 주가 차트'의 시세는 방문자의 브라우저가 TradingView에서 바로 받으며, 이 사이트에 저장하지 않습니다.
""")
    st.stop()
st.subheader("직접 내려받아야 하는 자료")
st.markdown("""
1. **SEIBro 해외주식 보관금액**: [seibro.or.kr](https://seibro.or.kr/)에서 종목별 보관금액을 내려받아
   '자료 갱신' 화면에 올립니다.
2. **KRX 개인 순매수**: [data.krx.co.kr](https://data.krx.co.kr/)에 로그인해 투자자별 거래실적(개별종목)을
   일별추이·거래대금·순매수로 조회하고 CSV로 내려받아 `python -m src.pipeline krx 파일 --symbol 005930.KS` 로 가져옵니다.
""")
