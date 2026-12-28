"""테스트용 합성 시세. 실제 데이터가 아니며 앱에서는 사용하지 않습니다."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def synthetic_prices(seed=0, days=1500, vol=0.02, start=100.0, end="2026-12-24"):
    rng = np.random.default_rng(seed)
    index = pd.bdate_range(end=end, periods=days)
    close = start * np.exp(np.cumsum(rng.normal(0.0003, vol, days)))
    open_ = close * np.exp(rng.normal(0, vol / 3, days))
    high = np.maximum(open_, close) * (1 + rng.uniform(0, vol / 2, days))
    low = np.minimum(open_, close) * (1 - rng.uniform(0, vol / 2, days))
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close,
                         "volume": rng.integers(1e6, 5e6, days).astype(float)}, index=index)


@pytest.fixture
def prices():
    return synthetic_prices()


@pytest.fixture(autouse=True)
def private_mode(monkeypatch):
    """내려받은 저장소에는 공개용 자료만 있어도 테스트는 일반 모드에서 시작합니다."""
    from config import settings
    monkeypatch.setattr(settings, "PUBLIC_MODE", False)
