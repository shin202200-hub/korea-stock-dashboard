"""머신러닝 입력값과 목표값."""
from __future__ import annotations

import numpy as np
import pandas as pd

from config import settings
from src.data_processing.indicators import add_indicators

FEATURES = ["ret_1", "ret_5", "ret_20", "ret_60", "vol_20", "vol_60", "gap_sma20", "gap_sma60",
            "gap_sma200", "rsi14", "macd_ratio", "volume_ratio"]


def build(df: pd.DataFrame, horizon: int = settings.FORECAST_HORIZON) -> pd.DataFrame:
    """target = 오늘 종가부터 horizon 거래일 뒤까지의 로그수익률."""
    d = add_indicators(df)
    log_close = np.log(d["close"])
    daily = log_close.diff()
    out = pd.DataFrame(index=d.index)
    for n in (1, 5, 20, 60):
        out[f"ret_{n}"] = log_close.diff(n)
    out["vol_20"], out["vol_60"] = daily.rolling(20).std(), daily.rolling(60).std()
    for n in (20, 60, 200):
        out[f"gap_sma{n}"] = d["close"] / d[f"sma{n}"] - 1
    out["rsi14"] = d["rsi14"] / 100
    out["macd_ratio"] = d["macd_hist"] / d["close"]
    out["volume_ratio"] = d["volume"] / d["volume"].rolling(20).mean()
    out = out.replace([np.inf, -np.inf], np.nan)
    out["target"] = log_close.shift(-horizon) - log_close
    return out
