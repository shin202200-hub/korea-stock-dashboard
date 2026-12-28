"""Yahoo Finance 시세 수집. yfinance 를 우선 쓰고 실패하면 차트 API 를 직접 호출합니다.

주가는 모두 분할·배당 조정값입니다. 조정하지 않으면 분할일이 급락으로 잡힙니다.
"""
from __future__ import annotations

import logging

import pandas as pd
import requests

from config import settings

log = logging.getLogger(__name__)
COLUMNS = ["open", "high", "low", "close", "volume"]
CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
HEADERS = {"User-Agent": "Mozilla/5.0"}


def _from_yfinance(symbol: str, start: str) -> pd.DataFrame:
    import yfinance as yf

    df = yf.Ticker(symbol).history(start=start, auto_adjust=True, actions=False)
    if df.empty:
        raise ValueError("yfinance 응답이 비어 있습니다")
    df = df.rename(columns=str.lower)[COLUMNS]
    df.index = pd.DatetimeIndex(df.index).tz_localize(None).normalize()
    return df


def parse_chart(payload: dict) -> pd.DataFrame:
    """Yahoo 차트 JSON 을 조정 OHLCV 로 변환합니다."""
    result = payload["chart"]["result"][0]
    quote = result["indicators"]["quote"][0]
    zone = result["meta"].get("exchangeTimezoneName", "UTC")
    index = pd.to_datetime(result["timestamp"], unit="s", utc=True).tz_convert(zone)
    df = pd.DataFrame({c: quote[c] for c in COLUMNS}, index=index.tz_localize(None).normalize())
    adjusted = result["indicators"].get("adjclose")
    if adjusted:
        factor = pd.Series(adjusted[0]["adjclose"], index=df.index, dtype=float) / df["close"]
        df[["open", "high", "low", "close"]] = df[["open", "high", "low", "close"]].mul(factor, axis=0)
    return df.astype(float)


def _from_chart_api(symbol: str, start: str) -> pd.DataFrame:
    params = {"period1": int(pd.Timestamp(start, tz="UTC").timestamp()),
              "period2": int(pd.Timestamp.now(tz="UTC").timestamp()),
              "interval": "1d", "events": "div,splits"}
    r = requests.get(CHART_URL.format(symbol=symbol), params=params, headers=HEADERS, timeout=20)
    r.raise_for_status()
    return parse_chart(r.json())


def fetch_ohlcv(symbol: str, start: str = settings.HISTORY_START) -> tuple[pd.DataFrame, str]:
    """(OHLCV, 출처 이름)을 돌려줍니다."""
    try:
        return _from_yfinance(symbol, start), "Yahoo Finance (yfinance)"
    except Exception as exc:  # yfinance 는 버전마다 예외 종류가 달라 넓게 받습니다.
        log.warning("%s: yfinance 실패, 차트 API 로 재시도 (%s)", symbol, exc)
        return _from_chart_api(symbol, start), "Yahoo Finance (chart API)"
