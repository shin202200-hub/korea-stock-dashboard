"""국내 시세와 개인 순매수 수집.

pykrx 를 쓰지 않는 이유
  1) pykrx 1.2.x 는 pandas<3 을 요구해 기존 1_eda 환경의 pandas 3.1.2 와 충돌합니다.
  2) 시세 기본값은 pykrx 도 네이버 금융 차트에서 가져오므로 같은 출처를 직접 읽습니다.
  3) 투자자별 거래는 KRX 회원 로그인이 필요해 CSV 내려받기 파일을 읽습니다.
"""
from __future__ import annotations

import io
import logging
import re

import pandas as pd
import requests

from config import settings
from src.data_collection import us_stock

log = logging.getLogger(__name__)
NAVER_URL = "https://fchart.stock.naver.com/sise.nhn"


def parse_naver(xml_text: str) -> pd.DataFrame:
    rows = [m.split("|") for m in re.findall(r'data="([^"]+)"', xml_text)]
    if not rows:
        raise ValueError("네이버 시세 응답이 비어 있습니다")
    df = pd.DataFrame(rows, columns=["date", *us_stock.COLUMNS])
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    df = df.set_index("date")[us_stock.COLUMNS].apply(pd.to_numeric, errors="coerce")
    # 거래정지일은 시가·고가·저가가 0 으로 옵니다.
    return df[df["open"] > 0]


def _from_naver(code: str, start: str) -> pd.DataFrame:
    days = (pd.Timestamp.now() - pd.Timestamp(start)).days
    r = requests.get(NAVER_URL, params={"symbol": code, "timeframe": "day", "count": days,
                                        "requestType": "0"},
                     headers=us_stock.HEADERS, timeout=20)
    r.raise_for_status()
    return parse_naver(r.text).loc[start:]


def fetch_ohlcv(symbol: str, start: str = settings.HISTORY_START) -> tuple[pd.DataFrame, str]:
    try:
        return _from_naver(symbol.split(".")[0], start), "네이버 금융(KRX 시세, 분할 조정)"
    except (requests.RequestException, ValueError) as exc:
        log.warning("%s: 네이버 실패, Yahoo 로 재시도 (%s)", symbol, exc)
        return us_stock.fetch_ohlcv(symbol, start)


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp949"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("CSV 인코딩을 알 수 없습니다")


def read_krx_flows(raw: bytes, symbol: str) -> pd.DataFrame:
    """KRX 정보데이터시스템 [12009] 투자자별 거래실적(개별종목) 일별추이 CSV 를 읽습니다.

    '거래대금', '순매수' 로 조회한 파일이어야 하며 단위는 원입니다.
    """
    df = pd.read_csv(io.StringIO(_decode(raw)), thousands=",")
    df.columns = [str(c).strip() for c in df.columns]
    missing = {"일자", "개인"} - set(df.columns)
    if missing:
        raise ValueError(f"KRX CSV 에 필요한 열이 없습니다: {sorted(missing)}")
    return pd.DataFrame({
        "symbol": symbol,
        "date": pd.to_datetime(df["일자"].astype(str)).dt.strftime("%Y-%m-%d"),
        "individual_net": pd.to_numeric(df["개인"]),
        "source": "KRX 정보데이터시스템 투자자별 거래실적",
    })
