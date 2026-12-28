"""분기 실적. yfinance 의 손익계산서를 두 시장에 공통으로 씁니다."""
from __future__ import annotations

import pandas as pd

FIELDS = {"revenue": ["Total Revenue", "Operating Revenue"],
          "operating_income": ["Operating Income", "Total Operating Income As Reported"],
          "net_income": ["Net Income", "Net Income Common Stockholders"],
          "eps": ["Diluted EPS", "Basic EPS"]}


def parse_income(statement: pd.DataFrame, symbol: str) -> pd.DataFrame:
    rows = []
    for period in statement.columns:
        row = {"symbol": symbol, "period": pd.Timestamp(period).strftime("%Y-%m-%d"),
               "source": "Yahoo Finance 분기 손익계산서"}
        for field, names in FIELDS.items():
            row[field] = next((float(statement.at[n, period]) for n in names
                               if n in statement.index and pd.notna(statement.at[n, period])), None)
        rows.append(row)
    df = pd.DataFrame(rows)
    return df.dropna(subset=["revenue", "net_income"], how="all") if rows else df


def fetch_earnings(symbol: str) -> pd.DataFrame:
    import yfinance as yf

    return parse_income(yf.Ticker(symbol).quarterly_income_stmt, symbol)
