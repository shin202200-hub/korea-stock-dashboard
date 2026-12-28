import numpy as np
import pandas as pd
import pytest

from src.data_processing.indicators import add_indicators
from src.prediction import evaluation, scenarios
from src.prediction.baseline import NoChange
from src.prediction.features import build
from src.simulation import investment as inv


def test_split_orders():
    o = inv.split_orders(1_000_000, 100, 3, 0.1)
    assert o["주문가"].tolist() == pytest.approx([100, 90, 81])
    assert o["투자금"].sum() == pytest.approx(1_000_000)
    heavy = inv.split_orders(600, 100, 3, 0.1, "하락할수록 많이")
    assert heavy["투자금"].tolist() == pytest.approx([100, 200, 300])
    with pytest.raises(ValueError):
        inv.split_orders(0, 100, 1, 0)


def test_kr_profit_by_hand():
    costs = inv.Costs("KR", fee=0.0, sell_tax=0.002)
    filled = inv.fill(inv.split_orders(1_000_000, 100_000, 1, 0), 1, 0.0, True)
    out = inv.settle(filled, 120_000, 1, costs)
    assert out["shares"] == 10 and out["profit"] == pytest.approx(200_000 - 2_400)


def test_us_tax_only_above_deduction():
    costs = inv.Costs("US", fee=0.0, gain_tax=0.22, deduction=2_500_000)
    filled = inv.fill(inv.split_orders(10_000_000, 100, 1, 0), 1000, 0.0, True)
    assert inv.settle(filled, 120, 1000, costs)["tax"] == 0
    out = inv.settle(filled, 150, 1000, costs)
    assert out["tax"] == pytest.approx(550_000) and out["profit"] == pytest.approx(4_450_000)


def test_breakeven_gives_zero_profit():
    costs = inv.Costs.default("KR")
    filled = inv.fill(inv.split_orders(5_000_000, 70_000, 3, 0.05), 1, costs.fee, True)
    assert inv.settle(filled, inv.breakeven(filled, 1, costs), 1, costs)["profit"] == pytest.approx(0, abs=1)


def bars(rows):
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"],
                        index=pd.bdate_range("2026-01-01", periods=len(rows)))


def test_replay_fill_rules():
    costs = inv.Costs("KR", fee=0.0)
    orders = inv.split_orders(2_000, 100, 2, 0.1)
    # 첫날 고가가 목표가를 넘지만 같은 날 매도는 하지 않고, 둘째 날 갭 하락은 시가로 체결
    out = inv.replay(bars([(105, 130, 99, 101), (85, 88, 84, 86), (110, 125, 108, 120)]),
                     orders, 120, 1.0, costs)
    assert out["log"]["가격"].tolist() == [100, 85, 120]
    assert out["sold"] and out["unfilled"] == 0
    assert out["result"]["profit"] == pytest.approx(10 * 20 + 11 * 35)
    assert out["equity"].iloc[-1] == pytest.approx(2_000 + 585)


def test_replay_without_fill():
    out = inv.replay(bars([(105, 106, 104, 105)]), inv.split_orders(1_000, 90, 1, 0), None, 1.0,
                     inv.Costs("KR", 0.0))
    assert out["result"]["profit"] == 0 and out["unfilled"] == 1


def test_target_probability():
    paths = np.array([[90, 120], [120, 90], [100, 100.0]])
    assert inv.target_probability(paths, 95, 110) == {"buy": pytest.approx(2 / 3), "both": pytest.approx(1 / 3)}


def test_no_lookahead_in_walk_forward(prices):
    """시험 시점의 학습 목표값은 모두 시험 시작 전에 확정된 가격이어야 합니다."""
    data, seen = build(prices, 20), []

    class Spy(NoChange):
        def fit(self, X, y):
            seen.append(X.index[-1])
            return self
    pred = evaluation.walk_forward(data, [Spy], 20)
    position = {d: i for i, d in enumerate(data.index)}
    firsts = pred["date"].iloc[::3].tolist()
    assert all(position[last] + 20 < position[first] for last, first in zip(seen, firsts))


def test_forest_not_trusted_on_noise(prices):
    out = evaluation.evaluate(prices)
    assert out["usable"] and set(out["table"]["모델"]) == {"변동 없음", "과거 평균", "Random Forest"}
    assert not out["forest_passed"]     # 무작위 가격에서는 신호가 없어야 합니다.


def test_scenarios(prices):
    s = scenarios.build(prices["close"])
    end = s["lines"].iloc[-1]
    assert end["비관"] < end["중립"] < end["낙관"]
    assert s["lines"].index[-1] == pd.Timestamp("2027-12-31")
    zones = scenarios.buy_zones(add_indicators(prices), s)
    assert (zones["상단"] < s["last"]).all() and (zones["하단"] < zones["상단"]).all()
    assert zones["상단"].is_monotonic_decreasing


def test_coverage_is_calibrated_on_random_walk(prices):
    from conftest import synthetic_prices
    checks = [scenarios.coverage_check(synthetic_prices(seed=i, days=2300)["close"]) for i in range(8)]
    assert np.mean([c["actual"] for c in checks]) == pytest.approx(0.7, abs=0.2)
