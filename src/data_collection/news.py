"""급등락일 주변의 뉴스와 공시 수집. 기사 본문은 저장하지 않고 제목과 링크만 남깁니다."""
from __future__ import annotations

import time
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

import pandas as pd
import requests

from config import settings

RSS_URL = "https://news.google.com/rss/search"
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
SEC_FORMS = {"8-K": "주요 사건", "10-Q": "분기보고서", "10-K": "연간보고서", "6-K": "해외기업 수시보고",
             "20-F": "해외기업 연간보고서"}
COLUMNS = ["published", "title", "publisher", "link", "kind"]


def parse_rss(xml_bytes: bytes) -> pd.DataFrame:
    rows = []
    for item in ElementTree.fromstring(xml_bytes).iter("item"):
        publisher = item.findtext("source") or ""
        title = (item.findtext("title") or "").removesuffix(f" - {publisher}").strip()
        link = item.findtext("link") or ""
        if not title or not link.startswith("https://"):
            continue
        when = parsedate_to_datetime(item.findtext("pubDate"))
        rows.append({"published": pd.Timestamp(when).tz_convert("Asia/Seoul").strftime("%Y-%m-%d"),
                     "title": title, "publisher": publisher, "link": link, "kind": "뉴스"})
    return pd.DataFrame(rows, columns=COLUMNS)


def fetch_news(stock: settings.Stock, event_date: pd.Timestamp, limit: int = 8) -> pd.DataFrame:
    """사건 전날부터 이틀 뒤까지. 미국 장은 한국 시간으로 다음 날 새벽에 끝납니다."""
    start = event_date - pd.Timedelta(days=1)
    end = event_date + pd.Timedelta(days=3)     # before: 는 당일을 포함하지 않습니다.
    query = f"{stock.news_query or stock.name} 주가 after:{start:%Y-%m-%d} before:{end:%Y-%m-%d}"
    params = {"q": query, "hl": "ko", "gl": "KR", "ceid": "KR:ko"}
    r = requests.get(RSS_URL, params=params, timeout=20)
    if r.status_code >= 500 or r.status_code == 429:    # 일시적인 거절은 한 번만 다시 시도합니다.
        time.sleep(3)
        r = requests.get(RSS_URL, params=params, timeout=20)
    r.raise_for_status()
    df = parse_rss(r.content)
    inside = df["published"].between(f"{start:%Y-%m-%d}", f"{end:%Y-%m-%d}", inclusive="left")
    return df[inside].drop_duplicates("title").head(limit)


def _sec_get(url: str) -> dict:
    if not settings.SEC_USER_AGENT:
        raise RuntimeError("SEC_USER_AGENT 가 .env 에 없습니다")
    r = requests.get(url, headers={"User-Agent": settings.SEC_USER_AGENT}, timeout=20)
    r.raise_for_status()
    return r.json()


def sec_ciks() -> dict[str, int]:
    return {v["ticker"]: int(v["cik_str"]) for v in _sec_get(SEC_TICKERS).values()}


def parse_sec(payload: dict, cik: int) -> pd.DataFrame:
    recent = pd.DataFrame(payload["filings"]["recent"])
    recent = recent[recent["form"].isin(SEC_FORMS)]
    return pd.DataFrame([{
        "published": r.filingDate,
        "title": f"{r.form} {SEC_FORMS[r.form]}" + (f" (항목 {r.items})" if r.items else ""),
        "publisher": "SEC EDGAR", "kind": "공시",
        "link": f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                f"{r.accessionNumber.replace('-', '')}/{r.primaryDocument}",
    } for r in recent.itertuples()], columns=COLUMNS)


def fetch_sec_filings(cik: int) -> pd.DataFrame:
    return parse_sec(_sec_get(SEC_SUBMISSIONS.format(cik=cik)), cik)


def near_event(filings: pd.DataFrame, event_date: pd.Timestamp, days: int = 2) -> pd.DataFrame:
    when = pd.to_datetime(filings["published"])
    return filings[(when - event_date).abs() <= pd.Timedelta(days=days)]
