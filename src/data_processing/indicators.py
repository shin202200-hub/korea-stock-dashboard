"""기술적 지표. 모두 그날까지의 값만 사용하므로 미래 정보가 섞이지 않습니다."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(close: pd.Series, window: int) -> pd.Series:
    return close.rolling(window).mean()


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    """Wilder 방식 RSI."""
    change = close.diff()
    alpha = 1 / window
    gain = change.clip(lower=0).ewm(alpha=alpha, adjust=False, min_periods=window).mean()
    loss = (-change.clip(upper=0)).ewm(alpha=alpha, adjust=False, min_periods=window).mean()
    out = 100 - 100 / (1 + gain / loss.replace(0, np.nan))
    return out.mask((loss == 0) & (gain > 0), 100.0).mask((loss == 0) & (gain == 0), 50.0)


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = (close.ewm(span=fast, adjust=False, min_periods=fast).mean()
            - close.ewm(span=slow, adjust=False, min_periods=slow).mean())
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "macd_signal": sig, "macd_hist": line - sig})


def atr(df: pd.DataFrame, window: int = 14) -> pd.Series:
    prev = df["close"].shift()
    true_range = pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(),
                            (df["low"] - prev).abs()], axis=1).max(axis=1)
    return true_range.ewm(alpha=1 / window, adjust=False, min_periods=window).mean()


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    close = out["close"]
    for window in (20, 60, 120, 200):
        out[f"sma{window}"] = sma(close, window)
    std = close.rolling(20).std()
    out["bb_upper"], out["bb_lower"] = out["sma20"] + 2 * std, out["sma20"] - 2 * std
    out["rsi14"] = rsi(close)
    out["atr14"] = atr(out)
    return out.join(macd(close))
