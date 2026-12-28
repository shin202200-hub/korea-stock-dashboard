"""거래량·금리·환율·실적과 주가의 관계. 상관은 원인을 뜻하지 않습니다."""
from __future__ import annotations

import numpy as np
import pandas as pd

LABELS = {"us10y": "미국 10년물 금리 변화", "us2y": "미국 2년물 금리 변화",
          "usdkrw": "원/달러 환율 변화", "volume": "거래량 변화"}


def factor_frame(prices: pd.DataFrame, macro: pd.DataFrame, market: str) -> pd.DataFrame:
    """일간 변화율로 맞춘 표. 수준값끼리의 상관은 추세 때문에 부풀려집니다."""
    out = pd.DataFrame({"return": prices["close"].pct_change(),
                        "volume": np.log(prices["volume"].replace(0, np.nan)).diff()})
    for name in ("us10y", "us2y", "usdkrw"):
        if name not in macro:
            continue
        series = macro[name].dropna()
        change = series.pct_change() if name == "usdkrw" else series.diff()
        if market == "KR" and name != "usdkrw":
            # 한국 장이 열릴 때 알 수 있는 미국 금리는 전날 값입니다.
            change.index = change.index + pd.offsets.BDay(1)
            change = change[~change.index.duplicated(keep="last")]
        out[name] = change.reindex(out.index)
    return out


def correlations(frame: pd.DataFrame, start: str) -> pd.DataFrame:
    """상관계수와 95% 신뢰구간(피셔 변환)."""
    window = frame[frame.index >= start]
    rows = []
    for name, label in LABELS.items():
        if name not in window:
            continue
        pair = window[["return", name]].dropna()
        if len(pair) < 30 or pair[name].std() == 0:
            continue
        r = pair["return"].corr(pair[name])
        half = 1.96 / np.sqrt(len(pair) - 3)
        low, high = np.tanh(np.arctanh(r) - half), np.tanh(np.arctanh(r) + half)
        rows.append({"요인": label, "상관계수": r, "하한": low, "상한": high, "표본 수": len(pair),
                     "해석": "뚜렷하지 않음" if low <= 0 <= high else
                     ("함께 움직임" if r > 0 else "반대로 움직임")})
    return pd.DataFrame(rows)


def rate_changes(macro: pd.DataFrame, start: str) -> pd.DataFrame:
    """분석 기간에 연준 목표금리 상단이 바뀐 날."""
    if "fed_funds" not in macro:
        return pd.DataFrame(columns=["value", "change"])
    rate = macro["fed_funds"].dropna()
    out = pd.DataFrame({"value": rate, "change": rate.diff()})
    return out[(out["change"].abs() > 1e-9) & (out.index >= start)]


def quarter_returns(close: pd.Series, periods: pd.Series) -> list[float]:
    """분기 말마다 그 분기 동안의 주가 등락률. 실적 발표 뒤의 반응이 아닙니다."""
    out = []
    for period in pd.to_datetime(periods):
        before = period - pd.offsets.MonthEnd(3)
        start, end = close.asof(before), close.asof(period)
        out.append(end / start - 1 if close.index[-1] >= period else np.nan)
    return out


def earnings_trend(earnings: pd.DataFrame) -> pd.DataFrame:
    df = earnings.sort_values("period").copy()
    if df.empty:
        return df
    df["operating_margin"] = df["operating_income"] / df["revenue"]
    df["revenue_qoq"] = df["revenue"].pct_change(fill_method=None)
    df["net_income_qoq"] = df["net_income"].diff() / df["net_income"].shift().abs()
    return df
