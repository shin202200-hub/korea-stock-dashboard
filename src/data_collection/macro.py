"""금리와 환율. FRED 의 공개 CSV 는 인증키가 필요 없습니다."""
from __future__ import annotations

import io

import pandas as pd
import requests

from src.data_collection import us_stock

FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
FRED_SERIES = {"fed_funds": "DFEDTARU", "us10y": "DGS10", "us2y": "DGS2"}


def parse_fred(text: str, name: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(text), na_values=".")
    df.columns = ["date", "value"]
    df = df.dropna()
    return pd.DataFrame({"series": name, "date": df["date"].astype(str),
                         "value": df["value"].astype(float), "source": "FRED"})


def fetch_fred(name: str, start: str) -> pd.DataFrame:
    r = requests.get(FRED_URL, params={"id": FRED_SERIES[name], "cosd": start}, timeout=20)
    r.raise_for_status()
    return parse_fred(r.text, name)


def fetch_yahoo_series(name: str, symbol: str, start: str) -> pd.DataFrame:
    df, source = us_stock.fetch_ohlcv(symbol, start)
    close = df["close"].dropna()
    return pd.DataFrame({"series": name, "date": close.index.strftime("%Y-%m-%d"),
                         "value": close.to_numpy(), "source": source})


def fetch_all(start: str) -> tuple[pd.DataFrame, list[str]]:
    """수집한 표와 실패 메시지를 함께 돌려줍니다."""
    frames, errors = [], []
    jobs = [(name, lambda n=name: fetch_fred(n, start)) for name in FRED_SERIES]
    jobs.append(("usdkrw", lambda: fetch_yahoo_series("usdkrw", "KRW=X", start)))
    for name, job in jobs:
        try:
            frames.append(job())
        except Exception as exc:
            if name == "us10y":   # 10년물은 Yahoo 지수로 대신할 수 있습니다.
                try:
                    frames.append(fetch_yahoo_series(name, "^TNX", start))
                    continue
                except Exception as second:
                    exc = second
            errors.append(f"{name}: {type(exc).__name__}")
    return (pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()), errors
