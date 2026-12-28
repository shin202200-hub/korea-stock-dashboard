from __future__ import annotations

import pandas as pd
import streamlit as st

from config import settings
from dashboard import common
from src import pipeline
from src.data_collection import holdings as selection
from src.updater import updater

common.header("자료 갱신", note="버튼을 눌러야 새 자료를 받습니다. 대시보드를 여는 것만으로는 바뀌지 않습니다.")
current = common.load_holdings()


def as_of(market: str) -> str:
    part = current[current["market"] == market] if len(current) else current
    return part["as_of"].iloc[0] if len(part) else "없음"


@st.fragment(run_every=2 if updater.running else None)
def progress() -> None:
    if updater.running:
        percent, text = updater.progress()
        st.progress(percent, f"{percent}% · {text}")
        st.caption("다른 화면을 봐도 수집은 계속됩니다.")
    elif was_running:
        st.rerun()          # 수집이 끝났으니 화면 전체를 새 자료로 다시 그립니다.


with st.container(border=True):
    st.subheader("국내 순위와 전체 주가")
    latest = common.kr_ranking(selection.LATEST, settings.TOP_N)
    st.write("DART 소액주주 자료로 국내 TOP 5를 다시 계산하고, 미국·국내 종목의 주가, 환율, 금리, 실적, 뉴스를 새로 받습니다. "
             "3분 안팎 걸립니다.")
    st.caption(f"국내 주식 수 {as_of('KR')} · 국내 주가 {latest['as_of'].iloc[0] if len(latest) else '없음'} · "
               f"마지막 수집 {common.collected_at('국내 TOP 5 (DART)')}")
    if not settings.DART_API_KEY:
        st.warning("`.env`에 DART 인증키가 없어 국내 순위는 갱신되지 않습니다.")
    if st.button("지금 갱신하기", type="primary", disabled=updater.running, key="update_all"):
        updater.start("all")
        st.rerun()
    was_running = updater.running
    progress()
    result = updater.result()
    if result:
        ok, errors = result
        if ok:
            st.success("갱신이 끝났습니다. 종목별 결과는 '데이터 출처' 화면의 수집 기록에 있습니다.")
        else:
            st.error("일부 자료를 받지 못했습니다. 받지 못한 자료는 이전 값을 그대로 보여줍니다.\n\n"
                     + "\n".join(f"- {e}" for e in errors))
    st.caption("휴장일이나 장이 끝나기 전에는 직전 거래일 종가까지 받습니다. "
               "주식 수는 회사가 새 보고서를 낼 때만 바뀝니다.")

with st.container(border=True):
    st.subheader("미국 순위")
    st.write("SEIBro는 자동으로 받을 수 없어, 내려받은 파일을 여기에 올려야 순위가 바뀝니다.")
    st.caption(f"지금 순위의 기준일 {as_of('US')}")
    st.markdown("[SEIBro](https://seibro.or.kr/) → 국제거래 → 종목별내역(주식 TOP50) → 국가 **미국**, 구분 **보관금액**으로 조회한 뒤 내려받으세요.")
    a, b = st.columns([2, 1])
    file = a.file_uploader("SEIBro 파일 (CSV, 엑셀)", type=["csv", "xls", "xlsx"], key="seibro_file")
    today = pd.Timestamp.now(tz="Asia/Seoul").date()
    date = b.date_input("파일의 기준일", value=None, max_value=today, key="seibro_date",
                        help="SEIBro에서 조회할 때 고른 날짜입니다. 내려받은 날짜가 아닙니다.")
    if done := st.session_state.pop("seibro_done", None):
        st.success(done)
    if file and not date:
        st.info("파일의 기준일을 고르면 순위를 미리 보여줍니다.")
    elif file:
        try:
            top = selection.select_us_top(selection.read_seibro_table(file.getvalue(), file.name), f"{date}")
        except (ValueError, ImportError) as exc:
            st.error(f"이 파일로는 순위를 만들 수 없습니다. {exc}")
        else:
            before = current[current["market"] == "US"]["symbol"].tolist() if len(current) else []
            st.dataframe(pd.DataFrame({
                "순위": top["rank"], "종목": top["name"], "보관금액(억 달러)": top["value"] / 1e8,
                "이전 순위": [str(before.index(s) + 1) if s in before else "새로 진입" for s in top["symbol"]]}),
                hide_index=True, width="stretch",
                column_config={"보관금액(억 달러)": st.column_config.NumberColumn(format="%.1f")})
            if as_of("US") != "없음" and f"{date}" < as_of("US"):
                st.warning(f"지금 순위({as_of('US')})보다 오래된 자료입니다.")
            st.caption("SEIBro 화면의 금액과 같은지 확인한 뒤 적용하세요. 제외한 ETF·ETN: "
                       + (", ".join(top.attrs["excluded"]) or "없음"))
            if st.button("이 순위로 바꾸기", type="primary", disabled=updater.running, key="seibro_apply"):
                pipeline.import_seibro(file.getvalue(), file.name, f"{date}")
                st.cache_data.clear()
                missing = [s for s in top["symbol"] if common.prices(s).empty]
                if missing:         # 새로 들어온 종목만 시세와 뉴스를 받습니다.
                    updater.start("details", *missing)
                st.session_state["seibro_done"] = f"미국 순위를 {date} 기준으로 바꿨습니다." + (
                    " 새로 들어온 종목의 시세를 받는 중이며 진행 상황은 위에 나옵니다." if missing else "")
                st.rerun()
