"""2027년 말까지의 시나리오. 한 점을 맞히는 예측이 아니라 가능한 범위입니다.

중립선의 기울기는 (장기 성장률 가정)과 (종목 과거 추세)를 섞은 '가정'이고,
폭은 최근 5년 일간 수익률을 20일 묶음으로 다시 뽑아(block bootstrap) 만듭니다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from config import settings

LOOKBACK = 252 * 5
DRIFT_CAP = 0.5      # 과거 추세(연 로그수익률)를 반영할 때의 상·하한


def annual_drift(log_returns: np.ndarray, long_run: float = settings.LONG_RUN_RETURN,
                 weight: float = settings.DRIFT_WEIGHT) -> float:
    """중앙값 경로의 연 로그수익률."""
    history = float(np.clip(log_returns.mean() * 252, -DRIFT_CAP, DRIFT_CAP))
    return weight * history + (1 - weight) * float(np.log1p(long_run))


def simulate(log_returns: np.ndarray, days: int, drift: float,
             n_paths: int = settings.N_PATHS, block: int = settings.BLOCK_SIZE,
             seed: int = 42, tilt: float = 0.0,
             tilt_days: int = settings.FORECAST_HORIZON) -> np.ndarray:
    """누적 로그수익률 (n_paths, days). tilt 는 처음 tilt_days 에 나눠 더하는 모델 신호입니다."""
    if len(log_returns) < block * 2:
        raise ValueError("시뮬레이션에 쓸 과거 수익률이 부족합니다")
    rng = np.random.default_rng(seed)
    centered = log_returns - log_returns.mean()
    starts = rng.integers(0, len(centered) - block + 1, size=(n_paths, -(-days // block)))
    index = (starts[:, :, None] + np.arange(block)).reshape(n_paths, -1)[:, :days]
    steps = centered[index] + drift / 252
    steps[:, :tilt_days] += tilt / tilt_days
    return steps.cumsum(axis=1)


def build(close: pd.Series, end: str = settings.FORECAST_END,
          long_run: float = settings.LONG_RUN_RETURN, tilt: float = 0.0) -> dict:
    close = close.dropna()
    log_returns = np.log(close).diff().dropna().tail(LOOKBACK).to_numpy()
    dates = pd.bdate_range(close.index[-1] + pd.offsets.BDay(1), end)
    if dates.empty:
        raise ValueError("예측 종료일이 최신 거래일보다 앞섭니다")
    drift = annual_drift(log_returns, long_run)
    paths = close.iloc[-1] * np.exp(simulate(log_returns, len(dates), drift, tilt=tilt))
    lines = pd.DataFrame({name: np.quantile(paths, q, axis=0)
                          for name, q in settings.SCENARIO_QUANTILES.items()}, index=dates)
    return {"lines": lines, "paths": paths, "drift": drift, "last": float(close.iloc[-1]),
            "from": close.index[-1], "loss_probability": float((paths[:, -1] < close.iloc[-1]).mean())}


def coverage_check(close: pd.Series, days: int = 252, step: int = 60) -> dict:
    """과거 시점마다 같은 방법으로 1년 범위를 만들어 실제 주가가 들어왔는지 셉니다."""
    close = close.dropna()
    low_q, high_q = settings.SCENARIO_QUANTILES["비관"], settings.SCENARIO_QUANTILES["낙관"]
    hits = []
    for origin in range(504, len(close) - days, step):
        history = np.log(close.iloc[:origin + 1]).diff().dropna().tail(LOOKBACK).to_numpy()
        total = simulate(history, days, annual_drift(history), n_paths=500)[:, -1]
        actual = np.log(close.iloc[origin + days] / close.iloc[origin])
        low, high = np.quantile(total, [low_q, high_q])
        hits.append(low <= actual <= high)
    return {"expected": high_q - low_q, "actual": float(np.mean(hits)) if hits else float("nan"),
            "n": len(hits)}


def buy_zones(indicators: pd.DataFrame, scenario: dict) -> pd.DataFrame:
    """현재가 아래의 참고 가격대. 고정 규칙으로 계산한 값이며 매수 권유가 아닙니다."""
    row, last = indicators.iloc[-1], scenario["last"]
    unit = row["atr14"]
    zones = [("1차 · 단기 눌림", last - 2 * unit, last - unit,
              "최근가에서 하루 평균 변동폭(ATR)의 1~2배 아래")]
    names = {"sma60": "60일선", "sma120": "120일선", "sma200": "200일선", "bb_lower": "볼린저 하단"}
    supports = sorted(((row[k], label) for k, label in names.items()
                       if pd.notna(row[k]) and 0 < row[k] < last - 2 * unit), reverse=True)
    if supports:
        price, label = supports[0]
        zones.append((f"2차 · {label} 부근", price - unit / 2, price + unit / 2,
                      f"1차 구간 아래에서 가장 가까운 지지선({label})"))
    quarter = min(62, len(scenario["lines"]) - 1)
    low, high = np.quantile(scenario["paths"][:, quarter], [0.10, 0.20])
    zones.append(("3차 · 비관 시나리오", low, high, "시뮬레이션 하위 10~20%의 3개월 뒤 가격"))
    neutral = scenario["lines"]["중립"].iloc[-1]
    table = pd.DataFrame(zones, columns=["구간", "하단", "상단", "계산 근거"])
    table = table[table["하단"] > 0].sort_values("상단", ascending=False)
    middle = (table["하단"] + table["상단"]) / 2
    table["현재가 대비"] = middle / last - 1
    table["중립 시나리오 수익률"] = neutral / middle - 1
    return table.reset_index(drop=True)
