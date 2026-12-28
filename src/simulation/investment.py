"""가상 투자 계산. 실제 주문 기능은 없습니다. 금액 단위는 원입니다."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from config import settings


@dataclass(frozen=True)
class Costs:
    market: str
    fee: float                       # 매수·매도 각각에 붙는 수수료율
    sell_tax: float = 0.0            # 국내 매도 거래세
    gain_tax: float = 0.0            # 해외 양도소득세
    deduction: float = 0.0           # 해외 양도소득 기본공제(원, 연 1회)

    @classmethod
    def default(cls, market: str, fee: float | None = None) -> "Costs":
        fee = settings.DEFAULT_FEE[market] if fee is None else fee
        if market == "US":
            return cls("US", fee, gain_tax=settings.US_GAIN_TAX,
                       deduction=settings.US_GAIN_DEDUCTION)
        return cls("KR", fee, sell_tax=settings.KR_SELL_TAX)


def split_orders(budget: float, first_price: float, n: int, drop: float,
                 weighting: str = "균등") -> pd.DataFrame:
    """분할매수 계획. drop 은 다음 주문까지 내려가는 비율(0.05 = 5%)."""
    if budget <= 0 or first_price <= 0:
        raise ValueError("투자금과 매수가는 0보다 커야 합니다")
    if n < 1 or not 0 <= drop < 1:
        raise ValueError("분할 횟수는 1 이상, 하락 간격은 0% 이상 100% 미만이어야 합니다")
    steps = np.arange(n)
    weights = np.ones(n) if weighting == "균등" else steps + 1.0
    return pd.DataFrame({"회차": steps + 1, "주문가": first_price * (1 - drop) ** steps,
                         "투자금": budget * weights / weights.sum()})


def fill(orders: pd.DataFrame, fx: float, fee: float, whole_shares: bool) -> pd.DataFrame:
    """주문가에 전부 체결됐을 때의 수량과 비용. 남은 돈은 현금으로 둡니다."""
    out = orders.copy()
    price_krw = out["주문가"] * fx
    shares = out["투자금"] / (price_krw * (1 + fee))
    out["수량"] = np.floor(shares + 1e-9) if whole_shares else shares
    out["매수금액"] = out["수량"] * price_krw
    out["수수료"] = out["매수금액"] * fee
    return out


def settle(filled: pd.DataFrame, sell_price: float, fx_sell: float, costs: Costs) -> dict:
    """전량 매도했을 때의 손익."""
    shares = float(filled["수량"].sum())
    invested = float((filled["매수금액"] + filled["수수료"]).sum())
    if shares == 0:
        return {"shares": 0.0, "invested": 0.0, "average": float("nan"), "proceeds": 0.0,
                "tax": 0.0, "profit": 0.0, "return": 0.0, "gross_profit": 0.0}
    gross = shares * sell_price * fx_sell
    fee = gross * costs.fee
    trade_tax = gross * costs.sell_tax
    gain = gross - fee - trade_tax - invested
    gain_tax = max(gain - costs.deduction, 0.0) * costs.gain_tax
    profit = gain - gain_tax
    return {"shares": shares, "invested": invested,
            "average": float((filled["주문가"] * filled["수량"]).sum() / shares),
            "proceeds": gross, "tax": trade_tax + gain_tax, "gross_profit": gain,
            "profit": profit, "return": profit / invested}


def breakeven(filled: pd.DataFrame, fx_sell: float, costs: Costs) -> float:
    """비용을 모두 뺀 손익이 0 이 되는 매도가. 이익이 없으면 양도세도 없습니다."""
    shares = float(filled["수량"].sum())
    if shares == 0:
        return float("nan")
    invested = float((filled["매수금액"] + filled["수수료"]).sum())
    return invested / (shares * fx_sell * (1 - costs.fee - costs.sell_tax))


def replay(prices: pd.DataFrame, orders: pd.DataFrame, sell_price: float | None,
           fx: pd.Series | float, costs: Costs, whole_shares: bool = True) -> dict:
    """실제 시세에 지정가 주문을 넣어 봅니다.

    매수: 저가가 주문가에 닿으면 체결. 시가가 더 낮으면 시가로 체결됩니다.
    매도: 첫 매수 '다음 날'부터 고가가 목표가에 닿으면 보유분 전량 매도하고 끝냅니다.
          같은 날의 고가와 저가 중 무엇이 먼저였는지 일봉으로는 알 수 없기 때문입니다.
    """
    rate = (pd.Series(fx, index=prices.index, dtype=float) if np.isscalar(fx) else
            fx.reindex(prices.index.union(fx.index)).ffill().reindex(prices.index).bfill())
    waiting = orders.to_dict("records")
    lots, log, equity = [], [], []
    budget = float(orders["투자금"].sum())
    cash, sold = budget, None
    for date, bar in prices.iterrows():
        held = sum(lot["수량"] for lot in lots)
        if held and sell_price and bar["high"] >= sell_price:
            price = max(sell_price, bar["open"])
            sold = settle(pd.DataFrame(lots), price, rate[date], costs)
            cash += sold["invested"] + sold["profit"]
            log.append({"날짜": date, "구분": "매도", "가격": price, "수량": held})
            equity.append((date, cash))
            break
        for order in [o for o in waiting if bar["low"] <= o["주문가"]]:
            price = min(order["주문가"], bar["open"])
            lot = fill(pd.DataFrame([{**order, "주문가": price}]), rate[date], costs.fee,
                       whole_shares).iloc[0].to_dict()
            waiting.remove(order)
            if lot["수량"] > 0:
                lots.append(lot)
                cash -= lot["매수금액"] + lot["수수료"]
                log.append({"날짜": date, "구분": f"매수 {int(order['회차'])}차", "가격": price,
                            "수량": lot["수량"]})
        equity.append((date, cash + sum(x["수량"] for x in lots) * bar["close"] * rate[date]))
    if sold is None and lots:       # 목표가에 닿지 않으면 마지막 종가로 평가합니다.
        result = settle(pd.DataFrame(lots), prices["close"].iloc[-1], rate.iloc[-1], costs)
    else:
        result = sold or settle(pd.DataFrame({"수량": [0.0], "매수금액": [0.0], "수수료": [0.0],
                                              "주문가": [0.0]}), 1.0, 1.0, costs)
    return {"result": result, "sold": sold is not None, "unfilled": len(waiting),
            "log": pd.DataFrame(log, columns=["날짜", "구분", "가격", "수량"]),
            "equity": pd.Series(dict(equity), dtype=float), "budget": budget}


def target_probability(paths: np.ndarray, buy_price: float, sell_price: float) -> dict:
    """시뮬레이션 경로에서 매수가에 닿을 확률과, 그 뒤 매도가까지 갈 확률."""
    touched = paths <= buy_price
    bought = touched.any(axis=1)
    first = np.where(bought, touched.argmax(axis=1), paths.shape[1])
    after = np.arange(paths.shape[1])[None, :] > first[:, None]
    reached = ((paths >= sell_price) & after).any(axis=1)
    return {"buy": float(bought.mean()), "both": float((bought & reached).mean())}
