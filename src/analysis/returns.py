"""수익률 요약과 원화 환산."""
from __future__ import annotations

import numpy as np
import pandas as pd


def period_summary(close: pd.Series, start: str) -> dict:
    """전년도 마지막 종가 대비 수익률, 최대 낙폭, 변동성."""
    before = close[close.index < start]
    window = close[close.index >= start]
    if window.empty:
        return {}
    base = before.iloc[-1] if len(before) else window.iloc[0]
    path = pd.concat([pd.Series([base]), window], ignore_index=True)
    return {
        "base": float(base),
        "last": float(window.iloc[-1]),
        "last_date": window.index[-1],
        "return": float(window.iloc[-1] / base - 1),
        "max_drawdown": float((path / path.cummax() - 1).min()),
        "volatility": float(np.log(path).diff().std() * np.sqrt(252)),
        "high": float(window.max()), "high_date": window.idxmax(),
        "low": float(window.min()), "low_date": window.idxmin(),
    }


def distribution(close: pd.Series, start: str) -> tuple[pd.Series, dict]:
    """하루 수익률과 요약 통계. 첨도는 정규분포가 0 인 값입니다."""
    daily = close.pct_change()
    daily = daily[daily.index >= start].dropna()
    return daily, {"평균": daily.mean(), "표준편차": daily.std(), "왜도": daily.skew(),
                   "첨도": daily.kurt(), "상승한 날": (daily > 0).mean()}


def to_krw(close_usd: pd.Series, usdkrw: pd.Series) -> pd.Series:
    """미국 종가를 그날(없으면 직전) 환율로 원화 환산합니다."""
    fx = usdkrw.dropna()
    return (close_usd * fx.reindex(close_usd.index.union(fx.index)).ffill()
            .reindex(close_usd.index)).dropna()


def rebase(close: pd.Series, start: str) -> pd.Series:
    """전년도 마지막 종가를 100 으로 맞춥니다."""
    before = close[close.index < start]
    window = close[close.index >= start]
    if window.empty:
        return window
    return window / (before.iloc[-1] if len(before) else window.iloc[0]) * 100
