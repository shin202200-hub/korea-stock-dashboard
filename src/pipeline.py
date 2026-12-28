"""수집 → 선정 → 뉴스 연결 → 저장.

    python -m src.pipeline all               전체 실행
    python -m src.pipeline details NVDA TSLA 고른 종목의 시세·실적·뉴스만
    python -m src.pipeline seibro FILE --as-of 2026-12-24
    python -m src.pipeline krx FILE --symbol 005930.KS
    python -m src.pipeline publish           인터넷 공개용 자료 만들기(실제 순위 + 가상 시세)

한 출처가 실패해도 나머지는 계속 진행하고, 실패 내용은 '데이터 출처' 화면에 남깁니다.
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

import pandas as pd

from config import settings
from src import public_data, storage
from src.analysis.volatility import daily_shocks
from src.data_collection import dart, fundamentals, holdings, kr_stock, macro, news, us_stock
from src.data_processing.cleaning import clean_prices, drop_unfinished
from src.data_processing.indicators import add_indicators

log = logging.getLogger("pipeline")
PAUSE = 0.3          # 무료 서비스에 부담을 주지 않도록 요청 사이에 쉽니다.


def progress(percent: float, text: str) -> None:
    """갱신 화면이 이 줄을 읽어 진행률을 보여줍니다."""
    log.info("[%d%%] %s", percent, text)


def collect_price(symbol: str) -> pd.DataFrame:
    fetch = us_stock.fetch_ohlcv if settings.STOCKS[symbol].market == "US" else kr_stock.fetch_ohlcv
    raw, source = fetch(symbol)
    df = drop_unfinished(clean_prices(raw), settings.STOCKS[symbol].market)
    table = df.reset_index(names="date").assign(symbol=symbol, source=source)
    table["date"] = table["date"].dt.strftime("%Y-%m-%d")
    storage.upsert("prices", table)
    storage.save_files(symbol, raw, add_indicators(df))
    return df


def collect_macro() -> None:
    df, errors = macro.fetch_all(settings.HISTORY_START)
    storage.upsert("macro", df)
    storage.log_status("금리·환율", not errors, len(df), df["date"].max() if len(df) else "",
                       "; ".join(errors))


def import_seibro(raw: bytes, filename: str, as_of: str) -> pd.DataFrame:
    as_of = pd.Timestamp(as_of).strftime("%Y-%m-%d")
    table = holdings.read_seibro_table(raw, filename)
    top = holdings.select_us_top(table, as_of)
    settings.RAW_DIR.mkdir(parents=True, exist_ok=True)
    original = settings.RAW_DIR / f"seibro_import_{as_of}{Path(filename).suffix.lower()}"
    original.write_bytes(raw)
    storage.replace_market_holdings("US", top)
    storage.log_status("미국 TOP 5 (SEIBro)", True, len(table), as_of,
                       "제외한 ETF·ETN: " + ", ".join(top.attrs["excluded"]))
    return top


def select_kr() -> pd.DataFrame:
    codes = dart.corp_codes()
    today = pd.Timestamp.now().normalize()
    frames, failed = [], []
    for i, stock in enumerate(settings.KR_CANDIDATES):
        progress(5 + 35 * i / len(settings.KR_CANDIDATES), f"국내 순위 자료: {stock.name}")
        try:
            rows = dart.fetch_minority(stock.symbol, codes[stock.code], today)
            if rows:
                prices = collect_price(stock.symbol)
                frames.append(dart.add_values(rows, prices))
        except Exception as exc:
            log.warning("%s 소액주주 자료 실패: %s", stock.name, exc)
            failed.append(stock.name)
        time.sleep(PAUSE)
    if not frames:
        raise RuntimeError("DART 소액주주 자료를 하나도 받지 못했습니다")
    data = pd.concat(frames, ignore_index=True)
    storage.upsert("minority", data)
    # 이번에 받지 못한 회사는 저장해 둔 자료를 씁니다. 연결이 끊겼다고 순위에서 빠지지 않습니다.
    known = storage.read("minority")["symbol"].nunique()
    if known < len(settings.KR_CANDIDATES) * 0.75:
        raise RuntimeError(f"후보 {len(settings.KR_CANDIDATES)}개 중 {known}개만 받아 순위를 정하지 않았습니다")
    top = holdings.stored_kr_ranking(holdings.SETTLEMENT)
    storage.replace_market_holdings("KR", top)
    storage.log_status("국내 TOP 5 (DART)", not failed, len(data), top["as_of"].iloc[0],
                       "실패: " + ", ".join(failed) if failed else "")
    return top


def collect_details(symbol: str) -> None:
    """시세, 실적, 급등락일 뉴스·공시."""
    stock = settings.STOCKS[symbol]
    prices = collect_price(symbol)
    storage.log_status(f"시세 {stock.name}", True, len(prices), f"{prices.index[-1]:%Y-%m-%d}")
    try:
        storage.upsert("earnings", fundamentals.fetch_earnings(symbol))
    except Exception as exc:
        storage.log_status(f"실적 {stock.name}", False, message=type(exc).__name__)

    prices = prices[prices.index <= settings.ANALYSIS_END]      # 급등·급락과 뉴스는 2026년만 다룹니다.
    events = daily_shocks(prices, settings.ANALYSIS_START)
    filings = pd.DataFrame(columns=news.COLUMNS)
    try:
        if stock.market == "US":
            filings = news.fetch_sec_filings(news.sec_ciks()[symbol])
        else:
            filings = dart.fetch_disclosures(dart.corp_codes()[stock.code], settings.ANALYSIS_START,
                                             f"{prices.index[-1]:%Y-%m-%d}")
        storage.log_status(f"공시 {stock.name}", True, len(filings))
    except Exception as exc:
        storage.log_status(f"공시 {stock.name}", False, message=str(exc)[:120])

    failures = 0
    for date in events.index:
        found = [news.near_event(filings, date)] if len(filings) else []
        try:
            found.append(news.fetch_news(stock, date))
        except Exception as exc:
            log.warning("%s %s 뉴스 실패: %s", stock.name, date.date(), type(exc).__name__)
            failures += 1
        for part in found:
            storage.upsert("news", part.assign(symbol=symbol, event_date=f"{date:%Y-%m-%d}"))
        time.sleep(PAUSE)
    storage.log_status(f"뉴스 {stock.name}", failures == 0, len(events),
                       message=f"급등락 {len(events)}일 중 {failures}일 실패" if failures else "")


def collect_all_details(symbols: list[str]) -> int:
    errors = 0
    for i, symbol in enumerate(symbols):
        progress(40 + 60 * i / len(symbols), f"시세와 뉴스: {settings.STOCKS[symbol].name}")
        try:
            collect_details(symbol)
        except Exception as exc:
            log.error("%s 수집 실패: %s", symbol, exc)
            storage.log_status(f"시세 {settings.STOCKS[symbol].name}", False, message=str(exc)[:200])
            errors += 1
    return errors


def run_all() -> int:
    errors = 0
    progress(0, "금리와 환율")
    try:
        collect_macro()
    except Exception as exc:
        log.error("금리·환율 수집 실패: %s", exc)
        errors += 1
    try:
        select_kr()
        storage.log_status("국내 TOP 5 갱신 시도", True)
    except Exception as exc:
        log.error("국내 TOP 5 선정 실패: %s", exc)
        # 마지막으로 성공한 수집 시각을 지우지 않도록 다른 이름으로 남깁니다.
        storage.log_status("국내 TOP 5 갱신 시도", False, message=str(exc)[:200])
        errors += 1
    selected = storage.read("holdings", "ORDER BY market DESC, rank")
    if not (selected["market"] == "US").any():
        log.error("미국 TOP 5 가 없습니다. SEIBro 파일을 먼저 가져오세요: "
                  "python -m src.pipeline seibro 파일 --as-of YYYY-MM-DD")
        errors += 1
    symbols = selected["symbol"].tolist()
    try:       # 최신 주가 기준으로만 5위 안에 드는 종목도 상세 화면을 열 수 있게 수집합니다.
        latest = holdings.stored_kr_ranking(holdings.LATEST)["symbol"]
        symbols += [s for s in latest if s not in symbols]
    except ValueError as exc:
        log.warning("최신 주가 기준 순위를 만들지 못했습니다: %s", exc)
    return errors + collect_all_details(symbols)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("all", help="전체 실행")
    p = sub.add_parser("details", help="고른 종목의 시세·실적·뉴스만 수집")
    p.add_argument("symbols", nargs="+", choices=list(settings.STOCKS))
    p = sub.add_parser("seibro", help="SEIBro 보관금액 파일로 미국 TOP 5 확정")
    p.add_argument("file", type=Path)
    p.add_argument("--as-of", required=True)
    p = sub.add_parser("krx", help="KRX 투자자별 거래실적 CSV 가져오기")
    p.add_argument("file", type=Path)
    p.add_argument("--symbol", required=True, choices=[s.symbol for s in settings.KR_CANDIDATES])
    sub.add_parser("publish", help="인터넷 공개용 자료 만들기")
    args = parser.parse_args(argv)
    settings.DB_PATH = settings.LOCAL_DB       # 수집한 실제 자료가 공개용 파일에 섞이지 않게 합니다.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.command == "all":
        return min(run_all(), 1)
    if args.command == "publish":
        print(f"공개용 자료를 만들었습니다: {public_data.build()}")
        return 0
    if args.command == "details":
        return min(collect_all_details(args.symbols), 1)
    if args.command == "seibro":
        print(import_seibro(args.file.read_bytes(), args.file.name, args.as_of)[["rank", "symbol", "name", "value"]])
    else:
        flows = kr_stock.read_krx_flows(args.file.read_bytes(), args.symbol)
        storage.upsert("flows", flows)
        storage.log_status(f"개인 순매수 {settings.STOCKS[args.symbol].name}", True, len(flows),
                           flows["date"].max())
    return 0


if __name__ == "__main__":
    sys.exit(main())
