"""시간 순서를 지키는 확장 창(walk-forward) 검증.

목표값이 20거래일 뒤 가격이라, 학습 끝과 시험 시작 사이를 20거래일 비우지 않으면
시험 기간의 가격이 학습 자료에 섞입니다. 그래서 그 구간을 버립니다(purge).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from config import settings
from src.prediction.baseline import HistoricalMean, NoChange
from src.prediction.features import FEATURES, build
from src.prediction.random_forest import ForestModel

MIN_TRAIN = 500
MIN_TEST_POINTS = 24


def walk_forward(data: pd.DataFrame, factories, horizon: int, step: int = 60) -> pd.DataFrame:
    """시험 표본은 목표 기간이 겹치지 않도록 horizon 거래일 간격으로만 뽑습니다."""
    data = data.dropna()
    rows = []
    for start in range(MIN_TRAIN + horizon, len(data), step):
        train = data.iloc[: start - horizon]
        test = data.iloc[start: start + step: horizon]
        for factory in factories:
            model = factory().fit(train[FEATURES], train["target"])
            for date, actual, pred in zip(test.index, test["target"], model.predict(test[FEATURES])):
                rows.append((model.name, date, actual, pred))
    return pd.DataFrame(rows, columns=["model", "date", "actual", "pred"])


def metrics(predictions: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for name, g in predictions.groupby("model", sort=False):
        error = g["pred"] - g["actual"]
        called = g[g["pred"] != 0]
        rows.append({"모델": name, "MAE": error.abs().mean(), "RMSE": np.sqrt((error ** 2).mean()),
                     "방향 적중률": (np.sign(called["pred"]) == np.sign(called["actual"])).mean()
                     if len(called) else np.nan, "시험 표본": len(g)})
    return pd.DataFrame(rows)


def compare_to(predictions: pd.DataFrame, model: str, baseline: str, seed: int = 0) -> dict:
    """절대오차 차이의 부트스트랩 95% 구간. 양수이면 model 이 더 정확합니다."""
    wide = predictions.assign(err=(predictions["pred"] - predictions["actual"]).abs()).pivot(
        index="date", columns="model", values="err")
    gain = (wide[baseline] - wide[model]).to_numpy()
    rng = np.random.default_rng(seed)
    means = rng.choice(gain, size=(2000, len(gain))).mean(axis=1)
    low, high = np.quantile(means, [0.025, 0.975])
    return {"gain": float(gain.mean()), "low": float(low), "high": float(high)}


def evaluate(prices: pd.DataFrame, horizon: int = settings.FORECAST_HORIZON) -> dict:
    """모델 비교 결과와, Random Forest 를 써도 되는지에 대한 판정."""
    data = build(prices, horizon)
    factories = (NoChange, HistoricalMean, ForestModel)
    predictions = walk_forward(data, factories, horizon)
    points = predictions["date"].nunique()
    if points < MIN_TEST_POINTS:
        return {"usable": False, "reason": f"시험 표본이 {points}개뿐이라 모델을 비교할 수 없습니다."}
    table = metrics(predictions)
    simple = table[table["모델"] != ForestModel.name]
    best = simple.loc[simple["MAE"].idxmin(), "모델"]
    test = compare_to(predictions, ForestModel.name, best)
    passed = test["low"] > 0
    known = data.dropna()
    latest = data[FEATURES].dropna().tail(1)
    final = ForestModel().fit(known[FEATURES], known["target"])
    return {
        "usable": True, "table": table, "predictions": predictions, "best_baseline": best,
        "comparison": test, "forest_passed": passed,
        "forest_forecast": float(final.predict(latest)[0]), "forecast_from": latest.index[0],
        "importance": pd.Series(final.model.feature_importances_, FEATURES).sort_values(),
    }
