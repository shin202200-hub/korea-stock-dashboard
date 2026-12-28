"""급등·급락 탐지.

1) 하루 충격: 직전 60거래일 변동성의 2.5배를 넘고 3% 이상 움직인 날.
   변동성은 전날까지의 값만 쓰므로 당시에도 똑같이 판정할 수 있었습니다.
2) 추세 구간: 고점과 저점을 잇는 지그재그. 지나고 나서야 정해지는 사후 분류입니다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from config import settings


def daily_shocks(df: pd.DataFrame, start: str, z: float = settings.EVENT_Z,
                 min_return: float = settings.EVENT_MIN_RETURN,
                 window: int = settings.EVENT_VOL_WINDOW) -> pd.DataFrame:
    ret = df["close"].pct_change()
    usual = ret.rolling(window).std().shift(1)
    volume_ratio = df["volume"] / df["volume"].rolling(20).mean().shift(1)
    out = pd.DataFrame({"close": df["close"], "return": ret, "z": ret / usual,
                        "volume_ratio": volume_ratio})
    out = out[(out["z"].abs() >= z) & (out["return"].abs() >= min_return) & (out.index >= start)]
    out.insert(0, "kind", np.where(out["return"] > 0, "급등", "급락"))
    return out


def swings(close: pd.Series, threshold: float) -> pd.DataFrame:
    """threshold 이상 되돌릴 때마다 구간을 끊습니다. 마지막 구간은 아직 진행 중입니다."""
    columns = ["start", "end", "start_price", "end_price", "return", "kind", "ongoing"]
    if len(close) < 2:
        return pd.DataFrame(columns=columns)
    values = close.to_numpy()
    pivots, low, high, direction = [], 0, 0, 0
    for i in range(1, len(values)):
        if values[i] > values[high]:
            high = i
        if values[i] < values[low]:
            low = i
        if direction >= 0 and values[i] <= values[high] * (1 - threshold):
            if direction == 0 and high != 0:
                pivots.append(0)
            pivots.append(high)
            direction, low = -1, i
        elif direction <= 0 and values[i] >= values[low] * (1 + threshold):
            if direction == 0 and low != 0:
                pivots.append(0)
            pivots.append(low)
            direction, high = 1, i
    pivots = [*(pivots or [0]), len(values) - 1]
    rows = []
    for a, b in zip(pivots, pivots[1:]):
        if a == b:
            continue
        change = values[b] / values[a] - 1
        rows.append([close.index[a], close.index[b], values[a], values[b], change,
                     "상승" if change > 0 else "하락", b == len(values) - 1])
    return pd.DataFrame(rows, columns=columns)


def swing_threshold(close: pd.Series) -> float:
    """종목의 변동성에 맞춘 구간 기준. 최소 10%, 최대 30%."""
    daily = close.pct_change().tail(252).std()
    return float(np.clip(2 * daily * np.sqrt(20), 0.10, 0.30))
