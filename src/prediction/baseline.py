"""머신러닝 모델이 반드시 이겨야 하는 단순 예측."""
from __future__ import annotations

import numpy as np


class NoChange:
    """주가가 그대로일 것이라는 예측(랜덤워크)."""
    name = "변동 없음"

    def fit(self, X, y):
        return self

    def predict(self, X):
        return np.zeros(len(X))


class HistoricalMean:
    """과거 평균 수익률이 이어진다는 예측."""
    name = "과거 평균"

    def fit(self, X, y):
        self.mean_ = float(np.mean(y))
        return self

    def predict(self, X):
        return np.full(len(X), self.mean_)
