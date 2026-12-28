"""Plotly 차트. 색은 역할로만 쓰고, 한 그림에 y축을 두 개 두지 않습니다.

상승은 빨강, 하락은 파랑(국내 관례)이며 ▲▼ 모양을 함께 써서 색만으로 구분하지 않습니다.
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

INK, MUTED, GRID, SURFACE = "#191919", "#666666", "#ececec", "#ffffff"
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]   # 순서 고정(색각 검증 완료)
UP, DOWN = "#ec4647", "#257de0"
FONT = "Pretendard, 'Malgun Gothic', 'Noto Sans KR', sans-serif"
SCENARIO_COLORS = {"낙관": UP, "중립": INK, "비관": DOWN}


def _style(fig: go.Figure, height: int, legend: bool = True) -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=8, r=16, t=36, b=8), paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE, font=dict(family=FONT, color=INK, size=13), hovermode="x unified",
        showlegend=legend, legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0),
        hoverlabel=dict(bgcolor=SURFACE), separators=".,")
    fig.update_xaxes(showgrid=False, linecolor=GRID, tickfont_color=MUTED, tickformat="%y.%m",
                     hoverformat="%Y-%m-%d")
    fig.update_yaxes(gridcolor=GRID, zeroline=False, tickfont_color=MUTED)
    return fig


def _number(currency: str) -> str:
    return ",.0f" if currency == "KRW" else ",.2f"


def ranking(df: pd.DataFrame, unit: str) -> go.Figure:
    d = df.sort_values("value")
    fig = go.Figure(go.Bar(x=d["value"], y=d["name"], orientation="h", width=0.55,
                           marker=dict(color=SERIES[0], cornerradius=4),
                           text=[f"{v:,.1f}" for v in d["value"]], textposition="outside",
                           textfont_color=INK, cliponaxis=False,
                           hovertemplate="%{y}: %{x:,.2f}" + unit + "<extra></extra>"))
    _style(fig, 260, legend=False)
    fig.update_layout(hovermode="closest", margin=dict(l=8, r=60, t=8, b=8))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(showgrid=False, tickfont_color=INK)
    return fig


def compare(series: dict[str, pd.Series]) -> go.Figure:
    """연초 = 100 으로 맞춘 비교. 색은 전달된 종목 순서에 고정됩니다."""
    fig = go.Figure()
    for color, (name, s) in zip(SERIES, series.items()):
        fig.add_scatter(x=s.index, y=s, name=name, mode="lines", line=dict(color=color, width=2),
                        hovertemplate="%{y:.1f}")
    fig.add_hline(y=100, line=dict(color=MUTED, width=1))
    return _style(fig, 380)


def price(df: pd.DataFrame, events: pd.DataFrame, currency: str, averages: list[int]) -> go.Figure:
    """위: 종가·이동평균·급등락, 아래: 거래량. 급등락 점은 클릭할 수 있습니다."""
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.78, 0.22],
                        vertical_spacing=0.04)
    fmt = _number(currency)
    hover = "%{x|%Y-%m-%d}<br>%{fullData.name} %{y:" + fmt + "}<extra></extra>"
    # 표시를 선에서 조금 띄웁니다. 겹치면 선이 클릭을 가로채 선택되지 않습니다.
    offset = (df["close"].max() - df["close"].min()) * 0.04
    fig.add_scatter(x=df.index, y=df["close"], name="종가", mode="lines",
                    line=dict(color=INK, width=2), hovertemplate=hover, row=1, col=1)
    for color, window in zip(SERIES[1:], averages):
        fig.add_scatter(x=df.index, y=df[f"sma{window}"], name=f"{window}일선", mode="lines",
                        line=dict(color=color, width=1.5), hovertemplate=hover,
                        row=1, col=1)
    for kind, color, symbol, side in (("급등", UP, "triangle-up", 1), ("급락", DOWN, "triangle-down", -1)):
        e = events[events["kind"] == kind]
        fig.add_scatter(x=e.index, y=e["close"] + side * offset, name=kind, mode="markers",
                        customdata=e.index.strftime("%Y-%m-%d"),
                        marker=dict(color=color, size=13, symbol=symbol,
                                    line=dict(color=SURFACE, width=2)),
                        text=[f"{r:+.1%}" for r in e["return"]], hovertemplate="%{x|%Y-%m-%d}<br>%{fullData.name} %{text}<extra></extra>",
                        row=1, col=1)
    fig.add_bar(x=df.index, y=df["volume"], name="거래량", marker_color="#b9bec6",
                hovertemplate="%{x|%Y-%m-%d}<br>거래량 %{y:,.0f}<extra></extra>", showlegend=False, row=2, col=1)
    _style(fig, 520)
    # 'x unified' 에서는 Streamlit 이 점 클릭을 받지 못합니다.
    fig.update_layout(hovermode="closest")
    fig.update_xaxes(showspikes=True, spikemode="across", spikethickness=1, spikecolor=GRID,
                     spikedash="solid")
    fig.update_yaxes(tickformat=fmt.replace(".2f", ".0f"), row=1, col=1)
    fig.update_yaxes(title=dict(text="거래량", font_color=MUTED), nticks=3, row=2, col=1)
    return fig


def oscillators(df: pd.DataFrame) -> go.Figure:
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.1,
                        subplot_titles=("RSI (14일)", "MACD (12·26·9)"))
    fig.add_scatter(x=df.index, y=df["rsi14"], name="RSI", line=dict(color=SERIES[0], width=2),
                    hovertemplate="%{y:.1f}", showlegend=False, row=1, col=1)
    for level, text in ((70, "과매수 70"), (30, "과매도 30")):
        fig.add_hline(y=level, line=dict(color=MUTED, width=1), annotation_text=text,
                      annotation_font_color=MUTED, row=1, col=1)
    fig.add_bar(x=df.index, y=df["macd_hist"], name="히스토그램", marker_color="#b9bec6",
                hovertemplate="%{y:,.2f}", row=2, col=1)
    fig.add_scatter(x=df.index, y=df["macd"], name="MACD", line=dict(color=SERIES[0], width=2),
                    hovertemplate="%{y:,.2f}", row=2, col=1)
    fig.add_scatter(x=df.index, y=df["macd_signal"], name="시그널",
                    line=dict(color=SERIES[1], width=2), hovertemplate="%{y:,.2f}", row=2, col=1)
    _style(fig, 440)
    fig.update_yaxes(range=[0, 100], row=1, col=1)
    fig.update_layout(legend=dict(y=-0.08, yanchor="top"))
    return fig


def histogram(daily: pd.Series) -> go.Figure:
    fig = go.Figure(go.Histogram(x=daily * 100, nbinsx=40, marker=dict(
        color=SERIES[0], line=dict(color=SURFACE, width=2)),
        hovertemplate="%{x}%: %{y}일<extra></extra>"))
    _style(fig, 280, legend=False)
    fig.update_layout(hovermode="closest")
    fig.update_xaxes(tickformat=".0f", hoverformat=".1f", title=dict(text="하루 수익률(%)", font_color=MUTED))
    fig.update_yaxes(title=dict(text="일수", font_color=MUTED))
    return fig


def correlation(df: pd.DataFrame) -> go.Figure:
    """상관계수와 95% 신뢰구간. 0 을 걸치면 회색으로 둡니다."""
    d = df.iloc[::-1]
    colors = [MUTED if r["해석"] == "뚜렷하지 않음" else (UP if r["상관계수"] > 0 else DOWN)
              for _, r in d.iterrows()]
    fig = go.Figure(go.Scatter(
        x=d["상관계수"], y=d["요인"], mode="markers+text", text=[f"{v:+.2f}" for v in d["상관계수"]],
        textposition="top center", marker=dict(color=colors, size=11),
        error_x=dict(array=d["상한"] - d["상관계수"], arrayminus=d["상관계수"] - d["하한"],
                     color=MUTED, thickness=1.5, width=0),
        hovertemplate="%{y}<br>상관계수 %{x:.2f}<extra></extra>"))
    _style(fig, 90 + 62 * len(d), legend=False)
    fig.update_layout(hovermode="closest")
    fig.add_vline(x=0, line=dict(color=MUTED, width=1))
    fig.update_xaxes(range=[-1, 1], tickformat=".1f")
    fig.update_yaxes(showgrid=False, tickfont_color=INK, range=[-0.6, len(d) - 0.3])
    return fig


def line(s: pd.Series, fmt: str = ",.2f", height: int = 240, step: bool = False) -> go.Figure:
    fig = go.Figure(go.Scatter(x=s.index, y=s, mode="lines", hovertemplate="%{y:" + fmt + "}<extra></extra>",
                               line=dict(color=SERIES[0], width=2, shape="hv" if step else "linear")))
    return _style(fig, height, legend=False)


def signed_bars(s: pd.Series, fmt: str = ",.0f", height: int = 240) -> go.Figure:
    """0 을 기준으로 한 막대(개인 순매수 등)."""
    fig = go.Figure(go.Bar(x=s.index, y=s, marker_color=[UP if v > 0 else DOWN for v in s],
                           hovertemplate="%{y:" + fmt + "}<extra></extra>"))
    return _style(fig, height, legend=False)


def earnings(df: pd.DataFrame, scale: float) -> go.Figure:
    fig = go.Figure()
    for color, (col, name) in zip(SERIES, (("revenue", "매출"), ("operating_income", "영업이익"),
                                           ("net_income", "순이익"))):
        fig.add_bar(x=df["period"].str[:7], y=df[col] / scale, name=name,
                    marker=dict(color=color, cornerradius=4), hovertemplate="%{y:,.1f}")
    _style(fig, 300)
    fig.update_layout(bargap=0.35, bargroupgap=0.08)
    fig.update_xaxes(type="category")
    return fig


def forecast(history: pd.Series, lines: pd.DataFrame, currency: str) -> go.Figure:
    fmt = _number(currency)
    fig = go.Figure()
    fig.add_scatter(x=history.index, y=history, name="실제 종가", line=dict(color=INK, width=2),
                    hovertemplate="%{y:" + fmt + "}")
    fig.add_scatter(x=lines.index, y=lines["낙관"], line=dict(width=0), showlegend=False,
                    hoverinfo="skip")
    fig.add_scatter(x=lines.index, y=lines["비관"], line=dict(width=0), fill="tonexty",
                    fillcolor="rgba(120,130,145,0.14)", showlegend=False, hoverinfo="skip")
    for name in ("낙관", "중립", "비관"):
        fig.add_scatter(x=lines.index, y=lines[name], name=f"{name} (모델 예측)",
                        line=dict(color=SCENARIO_COLORS[name], width=2, dash="dot"),
                        hovertemplate="%{y:" + fmt + "}")
        fig.add_annotation(x=lines.index[-1], y=lines[name].iloc[-1], text=name, showarrow=False,
                           xanchor="left", xshift=6, font_color=INK)
    _style(fig, 460)
    fig.update_layout(margin_r=48)
    fig.update_yaxes(tickformat=",.0f")
    return fig


def equity(s: pd.Series, log: pd.DataFrame, budget: float) -> go.Figure:
    fig = go.Figure(go.Scatter(x=s.index, y=s, name="평가 자산", mode="lines",
                               line=dict(color=SERIES[0], width=2), hovertemplate="%{y:,.0f}원"))
    fig.add_hline(y=budget, line=dict(color=MUTED, width=1), annotation_text="투자금",
                  annotation_font_color=MUTED)
    for mask, name, color, symbol in ((log["구분"].str.startswith("매수"), "매수", UP, "triangle-up"),
                                      (log["구분"] == "매도", "매도", DOWN, "triangle-down")):
        part = log[mask]
        if len(part):
            fig.add_scatter(x=part["날짜"], y=s.reindex(part["날짜"]), name=name, mode="markers",
                            text=part["구분"], hovertemplate="%{text}",
                            marker=dict(color=color, size=12, symbol=symbol,
                                        line=dict(color=SURFACE, width=2)))
    _style(fig, 340)
    fig.update_yaxes(tickformat=",.0f")
    return fig
