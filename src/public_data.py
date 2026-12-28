"""공개용 데이터베이스 만들기: python -m src.pipeline publish

Yahoo Finance 는 시세 재배포를 금지하고 네이버 시세도 공개 허락을 확인하지 못해, 공개 저장소에는
실제 시세·실적·금리·뉴스를 넣지 않습니다. 순위표만 실제 자료이고 나머지는 난수로 만든 가상 값입니다.
실제 주가로 오해하지 않도록 모든 종목이 같은 가격(100달러, 100,000원)에서 출발합니다.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from config import settings
from src import storage

SOURCE = "가상 시세(난수)"
START = "2021-01-04"
PRIVATE_KEYS = ("close", "latest_close", "latest_value", "settlement_value")   # 실제 종가가 드러나는 항목


def fake_prices(seed: int, end: str, start_price: float) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(START, end)
    steps = 0.018 * rng.standard_t(4, len(dates)) / np.sqrt(2) + 0.0003     # 가끔 급등·급락이 나오는 분포
    close = start_price * np.exp(np.cumsum(np.clip(steps, -0.15, 0.15)))
    open_ = close * np.exp(rng.normal(0, 0.006, len(dates)))
    return pd.DataFrame({
        "date": dates.strftime("%Y-%m-%d"), "open": open_, "close": close,
        "high": np.maximum(open_, close) * (1 + rng.uniform(0, 0.012, len(dates))),
        "low": np.minimum(open_, close) * (1 - rng.uniform(0, 0.012, len(dates))),
        "volume": np.round(rng.lognormal(15, 0.4, len(dates)) * (1 + 20 * np.abs(steps)))})


def fake_macro(end: str) -> pd.DataFrame:
    rng = np.random.default_rng(1000)
    dates = pd.bdate_range(START, end)
    policy = np.interp(np.arange(len(dates)) // 130, [0, 4, 7, 12], [1.0, 4.0, 4.0, 3.0])
    series = {"fed_funds": np.round(policy * 4) / 4}
    for name, level, size in (("us10y", 3.0, 0.04), ("us2y", 3.0, 0.04), ("usdkrw", 1300.0, 5.0)):
        walk = np.zeros(len(dates))
        noise = rng.normal(0, size, len(dates))
        for i in range(1, len(dates)):          # 평균으로 되돌아와 터무니없는 값이 되지 않습니다.
            walk[i] = 0.995 * walk[i - 1] + noise[i]
        series[name] = level + walk
    return pd.concat([pd.DataFrame({"series": name, "date": dates.strftime("%Y-%m-%d"), "value": values,
                                    "source": SOURCE}) for name, values in series.items()], ignore_index=True)


def fake_earnings(seed: int, scale: float, end: str) -> pd.DataFrame:
    rng = np.random.default_rng(seed + 500)
    periods = pd.date_range(end=pd.Timestamp(end) - pd.Timedelta(days=45), periods=6, freq="QE")
    revenue = 10 * scale * np.exp(np.cumsum(rng.normal(0.02, 0.06, 6)))
    operating = revenue * rng.uniform(0.1, 0.25, 6)
    return pd.DataFrame({"period": periods.strftime("%Y-%m-%d"), "revenue": revenue, "operating_income": operating,
                         "net_income": operating * 0.8, "eps": np.nan, "source": SOURCE})


def build(source_db=None, target=None):
    """내 컴퓨터의 순위로 공개용 데이터베이스를 새로 만들고 경로를 돌려줍니다."""
    source_db, target = source_db or settings.LOCAL_DB, target or settings.PUBLIC_DB
    top = storage.read("holdings", "ORDER BY market DESC, rank", path=source_db)
    if top.groupby("market").size().to_dict() != {"KR": settings.TOP_N, "US": settings.TOP_N}:
        raise ValueError("미국과 국내 TOP 5 가 모두 있어야 합니다. 먼저 자료를 수집하세요.")
    end = storage.read("prices", "ORDER BY date DESC LIMIT 1", path=source_db)["date"].iloc[0]
    top["detail"] = [json.dumps({k: v for k, v in json.loads(d).items() if k not in PRIVATE_KEYS},
                                ensure_ascii=False) for d in top["detail"]]
    # 예전 파일을 지우고 새로 만들어, 이전에 들어 있던 자료가 남지 않게 합니다.
    target.unlink(missing_ok=True)
    storage.upsert("holdings", top, target)
    storage.upsert("macro", fake_macro(end), target)
    for i, item in enumerate(top.itertuples()):
        price, scale = (100.0, 1e9) if item.market == "US" else (100_000.0, 1e12)
        storage.upsert("prices", fake_prices(i, end, price).assign(symbol=item.symbol, source=SOURCE), target)
        storage.upsert("earnings", fake_earnings(i, scale, end).assign(symbol=item.symbol), target)
    status = storage.read("status", "WHERE dataset IN ('미국 TOP 5 (SEIBro)', '국내 TOP 5 (DART)')", path=source_db)
    storage.upsert("status", status.assign(message=""), target)
    return target
