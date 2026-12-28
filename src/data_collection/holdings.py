"""TOP 5 선정.

미국: SEIBro 해외주식 종목별 보관금액(공식 집계)
국내: DART 소액주주 보유주식 수 × 결산 기준일 종가(공식 자료 기반 추정)
"""
from __future__ import annotations

import io
import json
import re

import pandas as pd

from config import settings
from src import storage

# 운용사·상품 이름으로 ETF/ETN 을 걸러냅니다.
FUND_PATTERN = re.compile(
    r"\b(ETF|ETN|ETP|FUND|INDEX|ISHARES|PROSHARES|DIREXION|SPDR|VANGUARD|INVESCO|GRANITESHARES|"
    r"YIELDMAX|SCHWAB|GLOBAL X|ROUNDHILL|DEFIANCE|T-REX|TRADR|LEVERAGE SHARES|WISDOMTREE|VANECK|"
    r"JPMORGAN .*INCOME|\d(\.\d+)?X|BULL|BEAR|ULTRA(PRO)?|TREASURY|BOND)\b", re.I)


SETTLEMENT, LATEST = "결산일 주가", "최신 주가"     # 국내 순위의 주가 기준


class UnresolvedHolding(ValueError):
    """상위권에 티커를 확정할 수 없는 종목이 있을 때 발생합니다."""


def _find(columns, *keywords) -> str:
    for keyword in keywords:
        for column in columns:
            if keyword in re.sub(r"\s", "", str(column)):
                return column
    raise ValueError(f"열을 찾을 수 없습니다: {keywords}")


def read_seibro_table(raw: bytes, filename: str) -> pd.DataFrame:
    """SEIBro 에서 내려받은 CSV 또는 엑셀을 [isin, name, value] 로 바꿉니다."""
    if filename.lower().endswith((".xls", ".xlsx")):
        if raw[:4] == b"PK\x03\x04" or raw[:4] == b"\xd0\xcf\x11\xe0":
            try:
                df = pd.read_excel(io.BytesIO(raw))
            except ImportError:
                raise ValueError("이 엑셀 형식을 읽는 패키지가 없습니다. 엑셀에서 'CSV UTF-8'로 "
                                 "다시 저장해 올려 주세요.") from None
        else:  # 확장자만 xls 이고 내용은 HTML 표인 경우
            df = pd.read_html(io.BytesIO(raw))[0]
    else:
        for encoding in ("utf-8-sig", "cp949"):
            try:
                df = pd.read_csv(io.BytesIO(raw), encoding=encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError("SEIBro 파일 인코딩을 알 수 없습니다")
    header = df.astype(str).apply(lambda r: r.str.contains("종목명").any(), axis=1)
    if not any("종목명" in str(c) for c in df.columns) and header.any():     # 제목 줄이 위에 붙은 파일
        df = df.loc[header.idxmax():]
        df = df.iloc[1:].set_axis(df.iloc[0].astype(str), axis=1)
    cols = list(df.columns)
    if (not any("보관" in str(c) for c in cols)
            and any(re.search("결제|매수|매도", str(c)) for c in cols)):
        raise ValueError("보관금액이 아니라 매매(결제)금액 자료입니다. SEIBro에서 구분을 '보관금액'으로 고르세요.")
    value = df[_find(cols, "보관금액", "금액")].astype(str).str.replace(r"[^\d.]", "", regex=True)
    table = pd.DataFrame({
        "isin": df[_find(cols, "ISIN", "종목코드")].astype(str).str.strip(),
        "name": df[_find(cols, "종목명")].astype(str).str.strip(),
        "value": pd.to_numeric(value, errors="coerce"),
    }).dropna(subset=["value"])
    if not 1e9 < table["value"].max() < 1e12:       # 1위 종목은 수백억 달러입니다.
        raise ValueError("보관금액의 단위가 달러가 아닌 것 같습니다. 파일의 금액 단위를 확인하세요.")
    return table


def select_us_top(table: pd.DataFrame, as_of: str, n: int = settings.TOP_N,
                  source: str = "한국예탁결제원 SEIBro 해외주식 종목별 보관금액") -> pd.DataFrame:
    """보관금액 순으로 ETF 를 제외한 개별 종목 n 개를 고릅니다."""
    rows, excluded = [], []
    for item in table.sort_values("value", ascending=False).itertuples():
        if len(rows) == n:
            break
        stock = settings.BY_ISIN.get(item.isin)
        if stock is None and FUND_PATTERN.search(item.name):
            excluded.append(item.name)
            continue
        if stock is None:
            raise UnresolvedHolding(
                f"{item.name} ({item.isin}) 의 티커를 모릅니다. 개별 기업이면 "
                "config/settings.py 의 US_CANDIDATES 에 추가하세요.")
        rows.append({"market": "US", "rank": len(rows) + 1, "symbol": stock.symbol,
                     "name": stock.name, "value": item.value, "currency": "USD", "as_of": as_of,
                     "kind": settings.OFFICIAL, "source": source,
                     "detail": json.dumps({"isin": item.isin, "seibro_name": item.name},
                                          ensure_ascii=False)})
    if len(rows) < n:
        raise ValueError(f"개별 종목이 {len(rows)}개뿐입니다. 더 많은 순위를 내려받으세요.")
    result = pd.DataFrame(rows)
    result.attrs["excluded"] = excluded
    return result


def align_to_date(minority: pd.DataFrame, closes: dict[str, pd.Series]) -> tuple[pd.DataFrame, str]:
    """모든 종목을 한 기준일의 종가로 맞춥니다.

    기준일은 종목의 3/4 이상이 보고한 가장 최근 결산일입니다. 그날 보고서에 소액주주 현황이
    없는 회사는 1년 안의 직전 보고서 주식 수를 쓰고 비고에 남깁니다.
    """
    if minority.empty:
        raise ValueError("소액주주 자료가 없습니다")
    counts = minority.groupby("stlm_dt")["symbol"].nunique()
    as_of = counts[counts >= minority["symbol"].nunique() * 0.75].index.max()
    if pd.isna(as_of):
        raise ValueError("소액주주 자료의 기준일이 회사마다 너무 달라 비교할 수 없습니다")
    oldest = (pd.Timestamp(as_of) - pd.Timedelta(days=366)).strftime("%Y-%m-%d")
    rows = []
    for symbol, group in minority.sort_values("stlm_dt").groupby("symbol"):
        group = group[group["stlm_dt"].between(oldest, as_of)]
        if group.empty:
            continue
        row = group.iloc[-1].to_dict()
        notes = [row["note"]] if isinstance(row.get("note"), str) and row["note"] else []
        if row["stlm_dt"] != as_of:
            notes.append(f"{row['report']}의 주식 수 사용")
        elif len(group) > 1 and (group.iloc[-2][["holders", "shares"]].tolist()
                                 == [row["holders"], row["shares"]]):
            notes.append(f"주주 자료가 {group.iloc[-2]['report']}와 같음(갱신되지 않은 값)")
        row["close"] = float(closes[symbol].asof(pd.Timestamp(as_of)))
        row["latest_close"] = float(closes[symbol].iloc[-1])
        row["latest_date"] = closes[symbol].index[-1]
        row["value"] = row["shares"] * row["close"]
        row["note"] = " · ".join(notes)
        rows.append(row)
    return pd.DataFrame(rows), as_of


def select_kr_top(minority: pd.DataFrame, closes: dict[str, pd.Series],
                  n: int = settings.TOP_N, basis: str = SETTLEMENT) -> pd.DataFrame:
    """소액주주 보유금액 추정 상위 n 개를 고릅니다.

    basis 는 어느 날의 주가를 곱할지만 정합니다. 주식 수는 두 경우 모두 결산일 자료입니다.
    """
    aligned, as_of = align_to_date(minority, closes)
    shares_as_of, source = as_of, "금융감독원 Open DART 소액주주 현황 × 기준일 종가"
    if basis == LATEST:
        newest = aligned["latest_date"].max()
        # 시세 수집이 멈춘 종목을 최신 가격인 것처럼 섞지 않습니다.
        aligned = aligned[aligned["latest_date"] >= newest - pd.Timedelta(days=7)]
        aligned = aligned.assign(value=aligned["shares"] * aligned["latest_close"])
        as_of = newest.strftime("%Y-%m-%d")
        source = f"금융감독원 Open DART 소액주주 현황({shares_as_of}) × 최신 종가"
    same = aligned.nlargest(n, "value").reset_index(drop=True)
    if len(same) < n:
        raise ValueError(f"{as_of} 기준 자료가 {len(same)}종목뿐입니다")
    return pd.DataFrame({
        "market": "KR", "rank": same.index + 1, "symbol": same["symbol"],
        "name": [settings.STOCKS[s].name for s in same["symbol"]], "value": same["value"],
        "currency": "KRW", "as_of": as_of, "kind": settings.ESTIMATE,
        "source": source,
        "detail": [json.dumps({"holders": r.holders, "shares": r.shares, "rate": r.rate,
                               "close": r.close, "report": r.report,
                               "note": r.note, "settlement_value": r.shares * r.close,
                               "latest_close": r.latest_close,
                               "latest_value": r.shares * r.latest_close,
                               "shares_as_of": shares_as_of,
                               "universe": len(aligned)}, ensure_ascii=False)
                   for r in same.itertuples()],
    })


def stored_kr_ranking(basis: str, n: int = settings.TOP_N) -> pd.DataFrame:
    """저장된 주식 수와 시세로 순위를 다시 계산합니다. 인터넷에 접속하지 않습니다."""
    minority = storage.read("minority")
    closes = {s: storage.load_prices(s)["close"] for s in minority["symbol"].unique()}
    closes = {s: c for s, c in closes.items() if len(c)}
    return select_kr_top(minority[minority["symbol"].isin(closes)], closes, n, basis)
