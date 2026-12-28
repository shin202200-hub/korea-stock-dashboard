"""Random Forest. 금융 자료는 잡음이 커서 잎 크기를 키워 과적합을 막습니다."""
from __future__ import annotations

from sklearn.ensemble import RandomForestRegressor


class ForestModel:
    name = "Random Forest"

    def __init__(self, seed: int = 42):
        self.model = RandomForestRegressor(n_estimators=200, max_depth=5, min_samples_leaf=30,
                                           max_features=0.5, random_state=seed, n_jobs=-1)

    def fit(self, X, y):
        self.model.fit(X, y)
        return self

    def predict(self, X):
        return self.model.predict(X)
