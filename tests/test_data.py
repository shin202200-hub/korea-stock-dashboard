import numpy as np
import pandas as pd
import pytest

from config import settings
from src import pipeline, storage
from src.analysis import factors, returns, volatility
from src.data_collection import dart, holdings, kr_stock, macro, news, us_stock
from src.data_processing import cleaning, indicators


def luhn_ok(isin):
    digits = "".join(str(int(c, 36)) for c in isin)
    total = sum(sum(divmod(int(d) * (2 if i % 2 else 1), 10)) for i, d in enumerate(digits[::-1]))
    return total % 10 == 0


def test_isin_check_digits():
    assert all(luhn_ok(s.isin) for s in settings.US_CANDIDATES)


def seibro(rows):
    return pd.DataFrame(rows, columns=["isin", "name", "value"])


US = [(s.isin, s.name, 100.0 - i) for i, s in enumerate(settings.US_CANDIDATES[:6])]


def test_us_top_excludes_etf_and_sorts():
    table = seibro([*US[::-1], ("US25459W4583", "DIREXION SEMICONDUCTOR DAILY 3X", 99.5)])
    top = holdings.select_us_top(table, "2026-12-24")
    assert list(top["symbol"]) == [s.symbol for s in settings.US_CANDIDATES[:5]]
    assert top.attrs["excluded"] == ["DIREXION SEMICONDUCTOR DAILY 3X"]
    assert set(top["kind"]) == {settings.OFFICIAL}


def test_us_top_refuses_unknown_company():
    with pytest.raises(holdings.UnresolvedHolding):
        holdings.select_us_top(seibro([*US, ("US0000000000", "MYSTERY CORP", 500.0)]), "2026-12-24")


def test_seibro_csv_cp949():
    raw = "순위,ISIN,종목명,보관금액(USD)\n1,US88160R1014,TESLA INC,\"23,420,210,000\"\n".encode("cp949")
    table = holdings.read_seibro_table(raw, "a.csv")
    assert table["value"].iloc[0] == 23_420_210_000


def minority_row(symbol, date, shares, holders=1.0, note=""):
    return {"symbol": symbol, "stlm_dt": date, "shares": shares, "holders": holders, "rate": 1.0,
            "close": 1.0, "value": 0.0, "report": date, "note": note}


def test_kr_top_uses_one_date_and_carries_forward():
    symbols = [s.symbol for s in settings.KR_CANDIDATES[:8]]
    rows = [minority_row(s, "2025-12-31", 10.0 + i) for i, s in enumerate(symbols)]
    rows += [minority_row(s, "2026-06-30", 20.0 + i) for i, s in enumerate(symbols[:7])]  # 하나는 미보고
    rows += [minority_row(symbols[0], "2026-09-30", 9999.0)]                              # 일부만 있는 최신일
    dates = pd.to_datetime(["2025-12-30", "2026-06-30", "2026-12-24"])
    closes = {s: pd.Series([1.0, 2.0, 5.0], index=dates) for s in symbols}
    closes[symbols[7]] = pd.Series([1.0, 100.0, 5.0], index=dates)
    top = holdings.select_kr_top(pd.DataFrame(rows), closes)
    assert set(top["as_of"]) == {"2026-06-30"} and set(top["kind"]) == {settings.ESTIMATE}
    assert top["symbol"].iloc[0] == symbols[7] and top["value"].iloc[0] == 1700   # 17주 × 6월 종가
    assert "2025-12-31" in top["detail"].iloc[0] and top["value"].iloc[1] == 52


def test_unrefreshed_minority_is_noted():
    symbols = [s.symbol for s in settings.KR_CANDIDATES[:5]]
    rows = [minority_row(s, d, 7.0) for s in symbols for d in ("2025-12-31", "2026-06-30")]
    closes = {s: pd.Series([1.0], index=[pd.Timestamp("2025-01-02")]) for s in symbols}
    aligned, _ = holdings.align_to_date(pd.DataFrame(rows), closes)
    assert aligned["note"].str.contains("갱신되지 않은 값").all()


def test_preferred_shares_are_removed():
    classes = dart.parse_share_classes({"list": [
        {"se": "보통주", "istc_totqy": "200", "distb_stock_co": "195"},
        {"se": "우선주", "istc_totqy": "60", "distb_stock_co": "58"},
        {"se": "합계", "istc_totqy": "260", "distb_stock_co": "253"}, {"se": "비고", "istc_totqy": "-"}]})
    mixed = dart.common_only({"shares": 170.0, "total_shares": 260.0}, classes)
    assert mixed["shares"] == 110 and mixed["reported_shares"] == 170 and "우선주" in mixed["note"]
    for total in (200.0, 195.0):       # 보통주만 센 회사는 손대지 않습니다.
        assert dart.common_only({"shares": 120.0, "total_shares": total}, classes)["shares"] == 120
    unknown = dart.common_only({"shares": 120.0, "total_shares": 260.0}, dart.parse_share_classes({}))
    assert "확인하지 못함" in unknown["note"]


def test_voting_share_labels_are_understood():
    """SK 의 2026년 반기보고서 표기."""
    classes = dart.parse_share_classes({"list": [
        {"se": "의결권있는 주식", "istc_totqy": "72,502,703", "distb_stock_co": "54,541,888"},
        {"se": "의결권없는 주식", "istc_totqy": "566,135", "distb_stock_co": "564,348"}]})
    row = dart.common_only({"shares": 28_264_752.0, "total_shares": 54_356_888.0}, classes)
    assert row["shares"] == 28_264_752 and row["note"] == ""


def test_old_database_gets_new_columns(tmp_path):
    import sqlite3
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE minority (symbol TEXT, stlm_dt TEXT, holders REAL, shares REAL, rate REAL, "
                "total_shares REAL, close REAL, value REAL, report TEXT, PRIMARY KEY (symbol, stlm_dt))")
    con.execute("INSERT INTO minority (symbol, stlm_dt, shares) VALUES ('A', '2025-12-31', 5)")
    con.commit()
    con.close()
    old = storage.read("minority", path=db)
    assert old["shares"].tolist() == [5] and {"note", "reported_shares"} <= set(old.columns)


def test_dart_minority_and_value():
    payload = {"list": [{"se": "소액주주", "shrholdr_co": "7,971,242", "hold_stock_co": "1,000",
                         "hold_stock_rate": "66.0%", "stock_tot_co": "-", "stlm_dt": "2026-06-28"}]}
    row = dart.parse_minority(payload, "005930.KS", "2026 반기보고서", "2026-06-30")
    assert row["holders"] == 7_971_242 and np.isnan(row["total_shares"])
    close = pd.DataFrame({"close": [50.0, 99.0]}, index=pd.to_datetime(["2026-06-26", "2026-06-29"]))
    assert dart.add_values([row], close)["value"].iloc[0] == 50_000   # 휴장일이면 직전 종가


def test_yahoo_chart_adjusts_split():
    payload = {"chart": {"result": [{
        "meta": {"exchangeTimezoneName": "America/New_York"}, "timestamp": [1767364200, 1767623400],
        "indicators": {"quote": [{"open": [100, 52], "high": [110, 55], "low": [90, 50],
                                  "close": [100, 50], "volume": [1, 2]}],
                       "adjclose": [{"adjclose": [50, 50]}]}}]}}
    df = us_stock.parse_chart(payload)
    assert list(df["close"]) == [50, 50] and df["open"].iloc[0] == 50
    assert df.index[0] == pd.Timestamp("2026-01-02")


def test_naver_drops_halted_days():
    xml = '<item data="20260102|10|12|9|11|100" /><item data="20260105|0|0|0|11|0" />'
    assert len(kr_stock.parse_naver(xml)) == 1


def test_krx_flows():
    raw = "일자,기관 합계,기타법인,개인,외국인 합계,전체\n2026/12/24,1,2,\"-3,000\",4,0\n".encode("cp949")
    flows = kr_stock.read_krx_flows(raw, "005930.KS")
    assert flows["individual_net"].iloc[0] == -3000 and flows["date"].iloc[0] == "2026-12-24"


def test_rss_and_fred_parsing():
    rss = b"""<rss><channel><item><title>\xea\xb8\xb0\xec\x82\xac - A</title><link>https://x/1</link>
    <pubDate>Thu, 24 Dec 2026 20:00:00 GMT</pubDate><source url="https://a">A</source></item>
    <item><title>bad</title><link>javascript:1</link></item></channel></rss>"""
    df = news.parse_rss(rss)
    assert df["title"].tolist() == ["기사"] and df["published"].iloc[0] == "2026-12-25"  # 한국 시간
    fred = macro.parse_fred("observation_date,DGS10\n2026-01-01,.\n2026-01-02,4.1\n", "us10y")
    assert fred["value"].tolist() == [4.1]


def test_cleaning_and_quality(prices):
    dirty = pd.concat([prices, prices.tail(1)])
    dirty.iloc[5, 0] = 0
    clean = cleaning.clean_prices(dirty)
    assert len(clean) == len(prices) - 1
    assert cleaning.quality_report(clean, pd.Timestamp("2026-12-28"))["판정"] == "정상"
    bad = clean.copy()
    bad.iloc[10, bad.columns.get_loc("high")] = 0.01
    assert "모순" in cleaning.quality_report(bad, pd.Timestamp("2026-12-28"))["판정"]


def test_indicators_use_past_only(prices):
    full = indicators.add_indicators(prices)
    part = indicators.add_indicators(prices.iloc[:800])
    pd.testing.assert_frame_equal(full.iloc[:800], part)
    assert full["rsi14"].dropna().between(0, 100).all()
    assert indicators.rsi(pd.Series(np.arange(1.0, 40))).iloc[-1] == 100


def test_shock_detection(prices):
    df = prices.copy()
    df.iloc[-10:, :4] *= 0.8
    events = volatility.daily_shocks(df, "2026-01-01")
    assert events.loc[df.index[-10], "kind"] == "급락"


def test_swings_cover_series():
    close = pd.Series([100, 130, 90, 120, 118.0], index=pd.bdate_range("2026-01-01", periods=5))
    s = volatility.swings(close, 0.2)
    assert s["kind"].tolist() == ["상승", "하락", "상승"]
    assert s["start"].iloc[0] == close.index[0] and s["end"].iloc[-1] == close.index[-1]


def test_period_summary_uses_previous_close():
    close = pd.Series([100, 110, 99.0], index=pd.to_datetime(["2025-12-31", "2026-01-02", "2026-01-05"]))
    out = returns.period_summary(close, "2026-01-01")
    assert out["return"] == pytest.approx(-0.01) and out["max_drawdown"] == pytest.approx(-0.1)


def test_kr_rates_are_lagged(prices):
    rate = pd.Series(np.arange(len(prices), dtype=float) ** 1.5, index=prices.index)
    m = pd.DataFrame({"us10y": rate})
    us, kr = (factors.factor_frame(prices, m, k)["us10y"] for k in ("US", "KR"))
    assert kr.iloc[10] == us.iloc[9]


def test_storage_roundtrip(tmp_path, prices):
    db = tmp_path / "t.db"
    table = prices.tail(3).reset_index(names="date").assign(symbol="TSLA", source="test")
    table["date"] = table["date"].dt.strftime("%Y-%m-%d")
    storage.upsert("prices", table, db)
    storage.upsert("prices", table, db)
    loaded = storage.load_prices("TSLA", db)
    assert len(loaded) == 3 and loaded["close"].iloc[-1] == pytest.approx(prices["close"].iloc[-1])


def test_dart_error_hides_key(monkeypatch):
    monkeypatch.setattr(settings, "DART_API_KEY", "SECRETKEY")

    def boom(*args, **kwargs):
        raise dart.requests.ConnectionError("https://x?crtfc_key=SECRETKEY")
    monkeypatch.setattr(dart.requests, "get", boom)
    with pytest.raises(dart.DartError) as err:
        dart._get("list.json")
    assert "SECRETKEY" not in str(err.value) and err.value.__cause__ is None


def test_unfinished_bar_is_dropped(prices):
    during, after = (pd.Timestamp(f"2026-12-24 {t}", tz="Asia/Seoul") for t in ("15:10", "16:10"))
    assert len(cleaning.drop_unfinished(prices, "KR", during)) == len(prices) - 1
    assert len(cleaning.drop_unfinished(prices, "KR", after)) == len(prices)


def test_real_seibro_ranking():
    """2026-12-24 SEIBro 원본 상위 20개."""
    path = settings.RAW_DIR / "seibro_us_holdings_20261224.csv"
    top = holdings.select_us_top(holdings.read_seibro_table(path.read_bytes(), path.name), "2026-12-24")
    assert list(top["symbol"]) == ["TSLA", "NVDA", "GOOGL", "AAPL", "PLTR"]
    assert len(top.attrs["excluded"]) == 3


def test_quarter_returns_use_quarter_ends():
    close = pd.Series([100.0, 120.0, 90.0], index=pd.to_datetime(["2026-03-31", "2026-06-30", "2026-08-01"]))
    out = factors.quarter_returns(close, pd.Series(["2026-06-30", "2026-09-30"]))
    assert out[0] == pytest.approx(0.2) and np.isnan(out[1])     # 끝나지 않은 분기는 비워 둡니다.


def test_raw_and_processed_files(tmp_path, monkeypatch, prices):
    monkeypatch.setattr(settings, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(settings, "PROCESSED_DIR", tmp_path / "processed")
    storage.save_files("TSLA", prices, indicators.add_indicators(prices))
    raw = pd.read_csv(tmp_path / "raw/prices/TSLA.csv", index_col="date", parse_dates=True)
    done = pd.read_parquet(tmp_path / "processed/prices/TSLA.parquet")
    assert len(raw) == len(done) == len(prices) and "rsi14" in done and "rsi14" not in raw


def test_distribution(prices):
    daily, stats = returns.distribution(prices["close"], "2026-01-01")
    assert daily.index[0].year == 2026 and stats["표준편차"] == pytest.approx(daily.std())


def test_kr_top_by_latest_price():
    symbols = [s.symbol for s in settings.KR_CANDIDATES[:7]]
    rows = [minority_row(s, "2026-06-30", 10.0) for s in symbols]
    dates = pd.to_datetime(["2026-06-30", "2026-12-28"])
    closes = {s: pd.Series([10.0 + i, 20.0 - i], index=dates) for i, s in enumerate(symbols)}
    closes[symbols[0]] = pd.Series([10.0, 999.0], index=pd.to_datetime(["2026-06-30", "2026-10-01"]))
    june = holdings.select_kr_top(pd.DataFrame(rows), closes)
    latest = holdings.select_kr_top(pd.DataFrame(rows), closes, basis=holdings.LATEST)
    assert june["symbol"].iloc[0] == symbols[6] and set(june["as_of"]) == {"2026-06-30"}
    assert latest["symbol"].tolist() == symbols[1:6]      # 시세가 끊긴 첫 종목은 빠집니다.
    assert set(latest["as_of"]) == {"2026-12-28"} and latest["value"].iloc[0] == 190
    assert '"shares_as_of": "2026-06-30"' in latest["detail"].iloc[0]


def test_reports_cover_a_year_before_the_settlement_date():
    """새해에 실행해도 직전 사업보고서까지 조회해야 반기 자료가 없는 회사가 남습니다."""
    settled = {d: [r[3] for r in dart.recent_reports(pd.Timestamp(d))] for d in ("2026-12-28", "2027-01-04")}
    assert settled["2027-01-04"][0] == "2026-12-31" and "2025-12-31" in settled["2027-01-04"]
    assert settled["2026-12-28"][0] == "2026-09-30" and "2025-12-31" in settled["2026-12-28"]


def test_kr_update_keeps_ranking_when_connection_fails(tmp_path, monkeypatch, prices):
    """갱신 도중 연결이 끊긴 회사는 저장된 자료를 쓰고, 자료가 너무 적으면 순위를 바꾸지 않습니다."""
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(pipeline, "PAUSE", 0)
    monkeypatch.setattr(dart, "corp_codes", lambda: {s.code: s.code for s in settings.KR_CANDIDATES})
    online = {s.symbol for s in settings.KR_CANDIDATES[:5]}
    sizes = {s.symbol: 1e6 * (i + 1) for i, s in enumerate(settings.KR_CANDIDATES)}

    def fetch(symbol, code, today):
        if symbol not in online:
            raise dart.DartError("끊김")
        return [{**minority_row(symbol, "2026-06-30", sizes[symbol]), "total_shares": 1e9, "reported_shares": 1.0}]

    def price(symbol):
        table = prices.reset_index(names="date").assign(symbol=symbol, source="합성")
        storage.upsert("prices", table.assign(date=table["date"].dt.strftime("%Y-%m-%d")))
        return prices

    monkeypatch.setattr(dart, "fetch_minority", fetch)
    monkeypatch.setattr(pipeline, "collect_price", price)
    with pytest.raises(RuntimeError, match="5개만"):
        pipeline.select_kr()
    online |= set(sizes)
    full = pipeline.select_kr()["symbol"].tolist()
    online -= set(list(sizes)[5:])
    assert pipeline.select_kr()["symbol"].tolist() == full == list(sizes)[:-6:-1]


def test_seibro_file_checks():
    trade = "종목코드,종목명,매수결제금액\nUS88160R1014,TESLA INC,22106616596\n".encode()
    with pytest.raises(ValueError, match="보관금액"):
        holdings.read_seibro_table(trade, "a.csv")
    titled = "SEIBro,,\n종목코드,종목명,보관금액\nUS88160R1014,TESLA INC,\"22,106,616,596\"\n".encode("cp949")
    assert holdings.read_seibro_table(titled, "a.csv")["value"].tolist() == [22106616596]
    millions = "종목코드,종목명,보관금액\nUS88160R1014,TESLA INC,22106\n".encode()
    with pytest.raises(ValueError, match="단위"):
        holdings.read_seibro_table(millions, "a.csv")
