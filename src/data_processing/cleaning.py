"""시세 정제와 품질 점검. 이상값은 지우거나 메우지 않고 보고합니다."""
from __future__ import annotations

import pandas as pd

PRICE = ["open", "high", "low", "close"]


def clean_prices(df: pd.DataFrame) -> pd.DataFrame:
    """날짜 정렬, 중복 제거, 가격이 없거나 0 이하인 행 제거."""
    out = df.copy()
    out.index = pd.DatetimeIndex(out.index).normalize()
    out = out[~out.index.duplicated(keep="last")].sort_index()
    return out[(out[PRICE] > 0).all(axis=1)]


def drop_unfinished(df: pd.DataFrame, market: str, now: pd.Timestamp | None = None) -> pd.DataFrame:
    """장이 끝나지 않은 오늘의 봉은 종가가 확정되지 않았으므로 뺍니다."""
    zone, close_hour = ("America/New_York", 16.5) if market == "US" else ("Asia/Seoul", 16.0)
    now = (now or pd.Timestamp.now(tz="UTC")).tz_convert(zone)
    today = now.tz_localize(None).normalize()
    if len(df) and df.index[-1] >= today and now.hour + now.minute / 60 < close_hour:
        return df[df.index < today]
    return df


def quality_report(df: pd.DataFrame, today: pd.Timestamp | None = None) -> dict:
    """대시보드의 '데이터 출처' 화면에 보여줄 점검 결과."""
    if df.empty:
        return {"행 수": 0, "판정": "자료 없음"}
    today = today or pd.Timestamp.now().normalize()
    returns = df["close"].pct_change()
    tolerance = df["close"] * 1e-6     # 조정 계수를 곱할 때 생기는 소수 오차
    broken = ((df["high"] + tolerance < df[["open", "close"]].max(axis=1))
              | (df["low"] - tolerance > df[["open", "close"]].min(axis=1)))
    gaps = df.index.to_series().diff().dt.days
    report = {
        "행 수": len(df),
        "시작일": df.index[0].strftime("%Y-%m-%d"),
        "최신 거래일": df.index[-1].strftime("%Y-%m-%d"),
        "고가·저가 모순": int(broken.sum()),
        "거래량 0": int((df["volume"].fillna(0) == 0).sum()),
        "11일 넘는 공백": int((gaps > 11).sum()),    # 추석 연휴도 11일을 넘지 않습니다.
        "하루 35% 초과 변동": int((returns.abs() > 0.35).sum()),
        "지연 일수": int((today - df.index[-1]).days),
    }
    problems = [k for k in ("고가·저가 모순", "11일 넘는 공백", "하루 35% 초과 변동") if report[k]]
    if report["지연 일수"] > 7:
        problems.append("지연 일수")
    report["판정"] = "정상" if not problems else "확인 필요: " + ", ".join(problems)
    return report
