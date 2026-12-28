"""모든 화면이 합성 데이터와 빈 데이터베이스에서 오류 없이 열리는지 확인합니다."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import streamlit as st
from conftest import synthetic_prices
from streamlit.testing.v1 import AppTest

from config import settings
from src import public_data, storage
from src.analysis.volatility import daily_shocks
from src.updater import Updater
from src.visualization import tradingview

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["overview", "stock_detail", "drivers", "forecast", "simulator", "sources", "update"]


def fill_database(db, end="2026-12-24"):
    """실제 시세가 아닌 합성 자료를 넣습니다."""
    rows = []
    for market, stocks in (("US", settings.US_CANDIDATES[:5]), ("KR", settings.KR_CANDIDATES[:5])):
        for i, s in enumerate(stocks):
            df = synthetic_prices(i, vol=0.015 + 0.004 * i, start=100 if market == "US" else 50_000, end=end)
            t = df.reset_index(names="date").assign(symbol=s.symbol, source="합성 테스트 자료")
            t["date"] = t["date"].dt.strftime("%Y-%m-%d")
            storage.upsert("prices", t, db)
            detail = {"holders": 1e6, "shares": 1e8, "rate": 60.0, "close": 1.0, "report": "합성",
                      "universe": 26}
            rows.append({"market": market, "rank": i + 1, "symbol": s.symbol, "name": s.name,
                         "value": (5 - i) * (1e10 if market == "US" else 1e14), "as_of": "2026-12-24",
                         "currency": s.currency, "source": "합성 테스트 자료", "detail": json.dumps(detail),
                         "kind": settings.OFFICIAL if market == "US" else settings.ESTIMATE})
            for event in daily_shocks(df, settings.ANALYSIS_START).index:
                storage.upsert("news", pd.DataFrame([{
                    "symbol": s.symbol, "event_date": f"{event:%Y-%m-%d}", "published": f"{event:%Y-%m-%d}",
                    "title": "[합성] 테스트 기사", "publisher": "테스트", "link": "https://example.com",
                    "kind": "뉴스"}]), db)
            storage.upsert("earnings", pd.DataFrame({
                "symbol": s.symbol, "period": ["2026-03-31", "2026-06-30", "2026-09-30"],
                "revenue": [5e12, 6e12, 7e12], "operating_income": [1e12, 1.2e12, 1.5e12],
                "net_income": [8e11, 9e11, 1e12], "eps": [1, 1.1, 1.2], "source": "합성"}), db)
    storage.upsert("holdings", pd.DataFrame(rows), db)
    # 6월 주가로는 앞의 다섯, 최신 주가로는 여섯째 종목이 1위가 되도록 만듭니다.
    for i, s in enumerate(settings.KR_CANDIDATES[:6]):
        if i == 5:
            t = pd.DataFrame({"symbol": s.symbol, "date": ["2026-06-30", "2026-12-24"], "open": 1.0, "high": 9e9,
                              "low": 1.0, "close": [1.0, 9e9], "volume": 1.0, "source": "합성 테스트 자료"})
            storage.upsert("prices", t, db)
        storage.upsert("minority", pd.DataFrame([{
            "symbol": s.symbol, "stlm_dt": "2026-06-30", "holders": 1e6, "shares": 1e8, "rate": 60.0,
            "total_shares": 2e8, "report": "합성", "reported_shares": 1e8, "note": ""}]), db)
    dates = pd.bdate_range("2021-01-01", end)
    rng = np.random.default_rng(9)
    for name, base, size in (("us10y", 4.0, 0.04), ("us2y", 3.8, 0.04), ("usdkrw", 1400, 5), ("fed_funds", 4, 0)):
        storage.upsert("macro", pd.DataFrame({"series": name, "date": dates.strftime("%Y-%m-%d"), "source": "합성",
                                              "value": base + np.cumsum(rng.normal(0, size, len(dates)))}), db)


@pytest.fixture(scope="module")
def filled(tmp_path_factory):
    db = tmp_path_factory.mktemp("db") / "t.db"
    fill_database(db)
    return db


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("state", ["filled", "empty"])
def test_page_opens(page, state, filled, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DB_PATH", filled if state == "filled" else tmp_path / "e.db")
    st.cache_data.clear()
    app = AppTest.from_file(str(ROOT / "dashboard" / f"{page}.py"), default_timeout=120).run()
    assert not app.exception, app.exception


@pytest.mark.parametrize("page,key", [("stock_detail", "detail_symbol"), ("simulator", "sim_symbol")])
def test_switching_stock(page, key, filled, monkeypatch):
    monkeypatch.setattr(settings, "DB_PATH", filled)
    st.cache_data.clear()
    app = AppTest.from_file(str(ROOT / "dashboard" / f"{page}.py"), default_timeout=120).run()
    app.selectbox(key=key).select("005930.KS").run()
    assert not app.exception, app.exception


def test_price_chart_events_are_clickable():
    """'x unified' 이거나 표시가 종가선과 겹치면 브라우저에서 클릭이 잡히지 않습니다."""
    from src.data_processing.indicators import add_indicators
    from src.visualization import charts
    df = add_indicators(synthetic_prices())
    events = daily_shocks(df, "2022-01-01")
    fig = charts.price(df, events, "USD", [20])
    marker = next(t for t in fig.data if t.name == "급락")
    assert fig.layout.hovermode == "closest"
    assert (marker.y < events[events["kind"] == "급락"]["close"]).all()


def test_kr_price_basis_switch(filled, monkeypatch):
    monkeypatch.setattr(settings, "DB_PATH", filled)
    st.cache_data.clear()
    app = AppTest.from_file(str(ROOT / "dashboard" / "overview.py"), default_timeout=120).run()
    newcomer = settings.KR_CANDIDATES[5].name
    assert newcomer not in app.dataframe[0].value["종목"].tolist()
    app.button_group(key="kr_basis_widget").set_value("최신 주가").run()
    assert not app.exception, app.exception
    assert app.dataframe[0].value["종목"].iloc[0] == newcomer
    assert any("주식 수 2026-06-30 · 주가 2026-12-24" in c.value for c in app.caption)


@pytest.fixture(scope="module")
def next_year(tmp_path_factory):
    db = tmp_path_factory.mktemp("db") / "2027.db"
    fill_database(db, end="2027-03-31")
    return db


@pytest.mark.parametrize("page", PAGES)
def test_pages_keep_2026_after_new_year(page, next_year, monkeypatch):
    monkeypatch.setattr(settings, "DB_PATH", next_year)
    st.cache_data.clear()
    app = AppTest.from_file(str(ROOT / "dashboard" / f"{page}.py"), default_timeout=120).run()
    assert not app.exception, app.exception
    if page == "overview":
        dates = pd.to_datetime(app.dataframe[1].value["종가 날짜"])
        assert (dates <= "2026-12-31").all() and (dates == "2026-12-31").any()
    if page == "stock_detail":
        assert app.metric[0].label == "종가 (12월 31일)"
    if page == "forecast":
        assert any("2027-03-31 종가에서 출발" in c.value for c in app.caption)


def test_seibro_upload_replaces_us_ranking(tmp_path, monkeypatch):
    raw = (settings.RAW_DIR / "seibro_us_holdings_20261224.csv").read_bytes()
    db = tmp_path / "t.db"
    fill_database(db)
    monkeypatch.setattr(settings, "DB_PATH", db)
    monkeypatch.setattr(settings, "RAW_DIR", tmp_path)
    started = []
    monkeypatch.setattr(Updater, "start", lambda self, *args: started.append(args))
    st.cache_data.clear()
    app = AppTest.from_file(str(ROOT / "dashboard" / "update.py"), default_timeout=120).run()
    app.file_uploader(key="seibro_file").set_value(("seibro.csv", raw, "text/csv"))
    app.date_input(key="seibro_date").set_value(pd.Timestamp("2026-12-24").date()).run()
    assert app.dataframe[0].value["종목"].tolist() == ["테슬라", "엔비디아", "알파벳 A", "애플", "팔란티어"]
    app.button(key="seibro_apply").click().run()
    assert not app.exception, app.exception
    saved = storage.read("holdings", "WHERE market = 'US' ORDER BY rank", path=db)
    assert saved["name"].iloc[0] == "테슬라" and (tmp_path / "seibro_import_2026-12-24.csv").exists()
    app.button(key="update_all").click().run()
    assert ("all",) in started


def test_updater_runs_in_background(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "t.db")
    job = Updater()
    job.log_path = tmp_path / "update.log"
    assert job.result() is None and not job.take_finished()
    assert job.start("details", "없는종목")          # 인자 검사에서 바로 끝나 인터넷에 접속하지 않습니다.
    assert not job.start("all")
    job.process.wait(60)
    ok, errors = job.result()
    assert not ok and errors and job.take_finished() and not job.take_finished()
    job.log_path.write_text("INFO [5%] 가\nINFO [40%] 시세와 뉴스: 테슬라\n", encoding="utf-8")
    assert job.progress() == (40, "시세와 뉴스: 테슬라")


def test_money_inputs_show_commas(filled, monkeypatch):
    monkeypatch.setattr(settings, "DB_PATH", filled)
    st.cache_data.clear()
    app = AppTest.from_file(str(ROOT / "dashboard" / "simulator.py"), default_timeout=120).run()
    assert app.text_input(key="budget").value == "10,000,000"
    before = app.metric[0].value
    app.text_input(key="budget").set_value("25000000원").run()
    assert app.text_input(key="budget").value == "25,000,000" and app.metric[0].value != before
    after = app.metric[0].value
    for wrong in ("천만", "-5", "1"):
        app.text_input(key="budget").set_value(wrong).run()
        assert app.text_input(key="budget").value == "25,000,000" and app.metric[0].value == after
        assert len(app.error) == 1
    app.selectbox(key="sim_symbol").select("005930.KS").run()
    assert not app.exception, app.exception
    price = app.text_input(key="buy_005930.KS").value
    assert "," in price and "." not in price


@pytest.fixture(scope="module")
def public(filled, tmp_path_factory):
    return public_data.build(filled, tmp_path_factory.mktemp("public") / "stocks.db")


def test_public_database_has_no_real_market_data(filled, public):
    assert storage.read("news", path=public).empty and storage.read("minority", path=public).empty
    for table in ("prices", "macro", "earnings"):
        assert set(storage.read(table, path=public)["source"]) == {public_data.SOURCE}
    real, shown = storage.read("holdings", path=filled), storage.read("holdings", path=public)
    assert shown["value"].tolist() == real["value"].tolist()
    assert not any(set(json.loads(d)) & set(public_data.PRIVATE_KEYS) for d in shown["detail"])
    first = storage.read("prices", path=public).sort_values("date").groupby("symbol")["close"].first()
    assert first.between(80, 120).sum() == 5 and first.between(80_000, 120_000).sum() == 5


@pytest.mark.parametrize("page", ["overview", "stock_detail", "drivers", "forecast", "simulator"])
def test_public_pages_say_data_is_fake(page, public, monkeypatch):
    monkeypatch.setattr(settings, "DB_PATH", public)
    monkeypatch.setattr(settings, "PUBLIC_MODE", True)
    st.cache_data.clear()
    app = AppTest.from_file(str(ROOT / "dashboard" / f"{page}.py"), default_timeout=120).run()
    assert not app.exception, app.exception
    assert "가상 값" in app.warning[0].value


def test_real_chart_page_only_embeds_us_stocks(public, monkeypatch):
    monkeypatch.setattr(settings, "DB_PATH", public)
    monkeypatch.setattr(settings, "PUBLIC_MODE", True)
    st.cache_data.clear()
    app = AppTest.from_file(str(ROOT / "dashboard" / "real_chart.py"), default_timeout=120).run()
    assert not app.exception, app.exception
    assert not app.warning and "실제 시세" in app.success[0].value       # 가상 자료 안내와 섞이지 않습니다.
    assert len(app.button_group(key="real_symbol").options) == settings.TOP_N


def test_tradingview_widget_code():
    html = tradingview.chart_html(settings.STOCKS["TSLA"])
    assert "NASDAQ:TSLA|12M" in html and "by TradingView" in html and "NASDAQ-TSLA" in html
    assert tradingview.symbol_of(settings.STOCKS["005930.KS"]) is None
    with pytest.raises(ValueError):
        tradingview.chart_html(settings.STOCKS["005930.KS"])
