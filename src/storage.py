"""SQLite 저장소. 같은 키로 다시 수집하면 최신 값으로 덮어씁니다."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone

import pandas as pd

from config import settings

SCHEMA = {
    "prices": ("symbol TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, "
               "volume REAL, source TEXT", "symbol, date"),
    "macro": ("series TEXT, date TEXT, value REAL, source TEXT", "series, date"),
    "holdings": ("market TEXT, rank INTEGER, symbol TEXT, name TEXT, value REAL, currency TEXT, "
                 "as_of TEXT, kind TEXT, source TEXT, detail TEXT", "market, rank"),
    "minority": ("symbol TEXT, stlm_dt TEXT, holders REAL, shares REAL, rate REAL, "
                 "total_shares REAL, close REAL, value REAL, report TEXT, "
                 "reported_shares REAL, note TEXT", "symbol, stlm_dt"),
    "flows": ("symbol TEXT, date TEXT, individual_net REAL, source TEXT", "symbol, date"),
    "earnings": ("symbol TEXT, period TEXT, revenue REAL, operating_income REAL, "
                 "net_income REAL, eps REAL, source TEXT", "symbol, period"),
    "news": ("symbol TEXT, event_date TEXT, published TEXT, title TEXT, publisher TEXT, "
             "link TEXT, kind TEXT", "symbol, event_date, link"),
    "status": ("dataset TEXT, ok INTEGER, rows INTEGER, as_of TEXT, message TEXT, "
               "collected_at TEXT", "dataset"),
}


def connect(path=None) -> sqlite3.Connection:
    path = path or settings.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    for table, (cols, key) in SCHEMA.items():
        con.execute(f"CREATE TABLE IF NOT EXISTS {table} ({cols}, PRIMARY KEY ({key}))")
        # 예전 버전에서 만든 DB 에 새 열을 추가합니다. 기존 자료는 그대로 둡니다.
        existing = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        for col in cols.split(", "):
            if col.split()[0] not in existing:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
    return con


def upsert(table: str, df: pd.DataFrame, path=None) -> int:
    if df.empty:
        return 0
    cols = [c.split()[0] for c in SCHEMA[table][0].split(", ")]
    data = df.reindex(columns=cols).astype(object)
    data = data.where(data.notna(), None)
    sql = f"INSERT OR REPLACE INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
    with closing(connect(path)) as con, con:
        con.executemany(sql, data.itertuples(index=False, name=None))
    return len(data)


def save_files(symbol: str, raw: pd.DataFrame, processed: pd.DataFrame) -> None:
    """받은 그대로의 시세는 CSV, 지표까지 계산한 표는 Parquet 으로 남깁니다.

    계산이 이상할 때 원본과 가공본을 나란히 비교하기 위한 사본이며, 화면은 SQLite 를 읽습니다.
    """
    for folder in (settings.RAW_DIR / "prices", settings.PROCESSED_DIR / "prices"):
        folder.mkdir(parents=True, exist_ok=True)
    raw.to_csv(settings.RAW_DIR / "prices" / f"{symbol}.csv", index_label="date",
               encoding="utf-8-sig")       # 엑셀에서 한글이 깨지지 않는 인코딩
    processed.to_parquet(settings.PROCESSED_DIR / "prices" / f"{symbol}.parquet")


def replace_market_holdings(market: str, df: pd.DataFrame, path=None) -> None:
    """순위표는 이전 순위가 남지 않도록 시장 단위로 통째로 교체합니다."""
    with closing(connect(path)) as con, con:
        con.execute("DELETE FROM holdings WHERE market = ?", (market,))
    upsert("holdings", df, path)


def read(table: str, where: str = "", params: tuple = (), path=None) -> pd.DataFrame:
    if table not in SCHEMA:
        raise ValueError(f"알 수 없는 테이블: {table}")
    with closing(connect(path)) as con:
        return pd.read_sql_query(f"SELECT * FROM {table} {where}", con, params=params)


def load_prices(symbol: str, path=None) -> pd.DataFrame:
    df = read("prices", "WHERE symbol = ? ORDER BY date", (symbol,), path)
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date")


def load_macro(path=None) -> pd.DataFrame:
    df = read("macro", path=path)
    if df.empty:
        return pd.DataFrame()
    df["date"] = pd.to_datetime(df["date"])
    return df.pivot(index="date", columns="series", values="value").sort_index()


def log_status(dataset: str, ok: bool, rows: int = 0, as_of: str = "", message: str = "",
               path=None) -> None:
    upsert("status", pd.DataFrame([{
        "dataset": dataset, "ok": int(ok), "rows": rows, "as_of": as_of, "message": message,
        "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }]), path)
