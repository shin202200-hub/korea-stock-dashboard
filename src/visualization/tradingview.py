"""TradingView 무료 위젯. 시세를 저장하지 않고 방문자의 브라우저가 TradingView 에서 바로 받습니다."""
from __future__ import annotations

import json

from config import settings

NYSE = {"TSM", "IONQ"}        # 나머지 미국 후보는 모두 나스닥 상장입니다.


def symbol_of(stock: settings.Stock) -> str | None:
    """위젯이 지원하지 않는 국내 종목은 None (한국거래소 시세는 외부 사이트 표시가 막혀 있음)."""
    if stock.market != "US":
        return None
    return f"{'NYSE' if stock.symbol in NYSE else 'NASDAQ'}:{stock.symbol}"


def chart_html(stock: settings.Stock, height: int = 480) -> str:
    """위젯 삽입 코드. 아래쪽 TradingView 표시와 링크는 이용 조건이라 지우면 안 됩니다."""
    symbol = symbol_of(stock)
    if symbol is None:
        raise ValueError(f"{stock.name} 은 TradingView 위젯에서 볼 수 없습니다")
    options = json.dumps({
        "symbols": [[stock.name, f"{symbol}|12M"]], "locale": "kr", "colorTheme": "light",
        "width": "100%", "height": height, "chartType": "area", "showVolume": True,
        "dateRanges": ["1m|30", "3m|60", "12m|1D", "60m|1W"]}, ensure_ascii=False)
    link = f"https://kr.tradingview.com/symbols/{symbol.replace(':', '-')}/"
    return f"""<div class="tradingview-widget-container">
<div class="tradingview-widget-container__widget"></div>
<div class="tradingview-widget-copyright" style="font:13px sans-serif;text-align:center;padding-top:8px">
<a href="{link}" rel="noopener nofollow" target="_blank">{stock.name} 차트</a> by TradingView</div>
<script src="https://s3.tradingview.com/external-embedding/embed-widget-symbol-overview.js" async>{options}</script>
</div>"""
