"""여러 화면이 함께 쓰는 데이터 읽기와 표시 도구."""
from __future__ import annotations

import re

import pandas as pd
import streamlit as st

from config import settings
from src import storage
from src.data_collection.holdings import LATEST, stored_kr_ranking
from src.data_processing.indicators import add_indicators

BADGE = {settings.OFFICIAL: "blue", settings.ESTIMATE: "orange", settings.MODEL: "violet",
         settings.MARKET: "gray"}
DISCLAIMER = "교육·분석용 자료이며 투자 권유가 아닙니다. 실제 주문 기능은 없습니다."
TTL = 600


PUBLIC_NOTICE = ("공개용 시연 화면입니다. 이 화면에서는 **TOP 10 순위와 금액만 실제 자료**이고, 주가·환율·금리·실적과 이를 이용한 "
                 "분석·예측은 모두 난수로 만든 **가상 값**입니다. 실제 종목의 성과나 전망이 아닙니다. "
                 "미국 종목의 실제 주가는 '실제 주가 차트' 메뉴에서 볼 수 있습니다.")


def badge(kind: str) -> str:
    if settings.PUBLIC_MODE and kind == settings.MARKET:
        return ":red-badge[가상 데이터]"
    return f":{BADGE[kind]}-badge[{kind}]"


def header(title: str, kind: str | None = None, note: str = "") -> None:
    st.title(title)
    if settings.PUBLIC_MODE:
        st.warning(PUBLIC_NOTICE)
    parts = [badge(kind)] if kind else []
    if note:
        parts.append(note)
    if parts:
        st.caption("  ".join(parts))


@st.cache_data(ttl=TTL)
def load_holdings() -> pd.DataFrame:
    return storage.read("holdings", "ORDER BY market DESC, rank")


@st.cache_data(ttl=TTL)
def prices(symbol: str) -> pd.DataFrame:
    return storage.load_prices(symbol)


def analysis_period(data):
    """2026년 마지막 날까지만 남깁니다. 앞 기간은 전년도 종가와 이동평균에 필요해 그대로 둡니다."""
    return data[data.index <= settings.ANALYSIS_END] if len(data) else data


@st.cache_data(ttl=TTL)
def with_indicators(symbol: str) -> pd.DataFrame:
    return add_indicators(prices(symbol))


@st.cache_data(ttl=TTL)
def macro() -> pd.DataFrame:
    return storage.load_macro()


@st.cache_data(ttl=TTL)
def table(name: str, symbol: str) -> pd.DataFrame:
    return storage.read(name, "WHERE symbol = ?", (symbol,))


@st.cache_data(ttl=TTL)
def kr_ranking(basis: str, n: int) -> pd.DataFrame:
    """소액주주 자료가 없으면 빈 표를 돌려줍니다."""
    try:
        return stored_kr_ranking(basis, n)
    except ValueError:
        return pd.DataFrame()


def all_symbols() -> list[str]:
    """두 기준 가운데 하나라도 TOP 5 에 드는 종목."""
    symbols = require_holdings()["symbol"].tolist()
    latest = kr_ranking(LATEST, settings.TOP_N)
    return symbols + [s for s in latest.get("symbol", []) if s not in symbols]


def require_holdings() -> pd.DataFrame:
    df = load_holdings()
    if df.empty:
        st.info("아직 수집된 데이터가 없습니다. '자료 갱신' 화면을 이용하거나 터미널에서 아래 명령을 실행하세요.")
        st.code("python -m src.pipeline seibro 내려받은파일.csv --as-of 2026-12-24\n"
                "python -m src.pipeline all", language="bash")
        st.stop()
    return df


def pick_stock(key: str) -> settings.Stock:
    """모든 화면이 같은 종목 선택을 공유합니다."""
    symbols = all_symbols()
    current = st.session_state.get("symbol", symbols[0])
    symbol = st.selectbox("종목", symbols, key=key,
                          index=symbols.index(current) if current in symbols else 0,
                          format_func=lambda s: f"{settings.STOCKS[s].name} ({settings.STOCKS[s].code})")
    st.session_state["symbol"] = symbol
    if prices(symbol).empty:
        st.warning("이 종목의 시세가 아직 없습니다. '자료 갱신' 화면에서 갱신하세요.")
        st.stop()
    return settings.STOCKS[symbol]


def collected_at(dataset: str) -> str:
    """수집 시각을 한국 시간으로 돌려줍니다."""
    row = storage.read("status", "WHERE dataset = ? AND rows > 0", (dataset,))
    if row.empty:
        return "기록 없음"
    when = pd.Timestamp(row["collected_at"].iloc[0]).tz_convert("Asia/Seoul")
    return f"{when:%Y-%m-%d %H:%M}"


def money(value: float, currency: str) -> str:
    return f"{value:,.0f}원" if currency == "KRW" else f"${value:,.2f}"


def parse_amount(text: str) -> float | None:
    """'1,000,000원' 처럼 쓴 금액을 숫자로 바꿉니다. 숫자가 아니면 None."""
    cleaned = re.sub(r"[,\s원$₩]", "", text)
    return float(cleaned) if re.fullmatch(r"\d+(\.\d*)?|\.\d+", cleaned) else None


def money_input(column, label: str, default: float, key: str, low: float, high: float,
                decimals: int = 0) -> float:
    """천 단위 쉼표를 보여주는 금액 입력칸.

    st.number_input 은 쉼표를 표시하지 못해 글자 입력칸을 씁니다. 잘못 넣으면 직전 값으로 되돌립니다.
    """
    saved, problem = f"{key}_value", f"{key}_problem"

    def show(value: float) -> str:
        return f"{value:,.{decimals}f}"

    def tidy() -> None:
        value = parse_amount(st.session_state[key])
        if value is not None and low <= round(value, decimals) <= high:
            st.session_state[saved] = round(value, decimals)
        else:
            st.session_state[problem] = f"{show(low)}부터 {show(high)}까지의 숫자로 넣어 주세요. 직전 값으로 되돌렸습니다."
        st.session_state[key] = show(st.session_state[saved])

    if key not in st.session_state:
        st.session_state[saved] = round(min(max(default, low), high), decimals)
        st.session_state[key] = show(st.session_state[saved])
    column.text_input(label, key=key, on_change=tidy)
    if message := st.session_state.pop(problem, None):
        column.error(message)
    return float(st.session_state[saved])


def latest_fx() -> float | None:
    m = macro()
    if "usdkrw" not in m or m["usdkrw"].dropna().empty:
        return None
    return float(m["usdkrw"].dropna().iloc[-1])
