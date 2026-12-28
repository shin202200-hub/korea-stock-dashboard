"""프로젝트 전역 설정: 경로, 기간, 종목 후보, 분석 파라미터."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # 테스트만 돌릴 때는 없어도 됩니다.
    def load_dotenv(*_args, **_kwargs):
        return False

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
LOCAL_DB = Path(os.getenv("STOCK_DB_PATH", ROOT / "data" / "database" / "stocks.db"))
PUBLIC_DB = ROOT / "data" / "public" / "stocks.db"
# 인터넷에 올린 앱에는 내 컴퓨터의 데이터베이스가 없으므로 저절로 공개용이 됩니다.
# 내 컴퓨터에서 미리 보려면 PUBLIC_MODE=1 streamlit run main.py
PUBLIC_MODE = os.getenv("PUBLIC_MODE") == "1" or (not LOCAL_DB.exists() and PUBLIC_DB.exists())
DB_PATH = PUBLIC_DB if PUBLIC_MODE else LOCAL_DB

DART_API_KEY = os.getenv("DART_API_KEY", "").strip()
SEC_USER_AGENT = os.getenv("SEC_USER_AGENT", "").strip()

# --- 기간 ---------------------------------------------------------------
ANALYSIS_START = "2026-01-01"   # 화면에 보여주는 분석 기간의 시작
ANALYSIS_END = "2026-12-31"     # 해가 바뀐 뒤 갱신해도 2027년 주가가 섞이지 않게 합니다
HISTORY_START = "2017-01-01"    # 모델 학습과 장기 이동평균에 쓰는 과거 구간
FORECAST_END = "2027-12-31"

# --- 데이터 구분 (요구사항 3-3) -------------------------------------------
OFFICIAL = "공식 집계"
ESTIMATE = "공식 자료 기반 추정"
MODEL = "모델 예측"
MARKET = "시장 데이터"          # 시세·환율처럼 집계나 추정이 아닌 원자료


@dataclass(frozen=True)
class Stock:
    symbol: str       # Yahoo Finance 심볼. 국내 종목은 005930.KS 형식
    name: str
    market: str       # "US" 또는 "KR"
    isin: str = ""
    news_query: str = ""

    @property
    def currency(self) -> str:
        return "USD" if self.market == "US" else "KRW"

    @property
    def code(self) -> str:
        return self.symbol.split(".")[0]


# SEIBro 는 종목을 ISIN 으로 식별하므로 ISIN 으로 티커를 찾습니다.
# 표에 없는 종목이 상위에 오르면 추정하지 않고 오류로 알려 줍니다.
US_CANDIDATES = [
    Stock("TSLA", "테슬라", "US", "US88160R1014"),
    Stock("NVDA", "엔비디아", "US", "US67066G1040"),
    Stock("GOOGL", "알파벳 A", "US", "US02079K3059", "알파벳 구글"),
    Stock("GOOG", "알파벳 C", "US", "US02079K1079", "알파벳 구글"),
    Stock("AAPL", "애플", "US", "US0378331005"),
    Stock("MSFT", "마이크로소프트", "US", "US5949181045"),
    Stock("PLTR", "팔란티어", "US", "US69608A1088"),
    Stock("AMZN", "아마존", "US", "US0231351067"),
    Stock("META", "메타", "US", "US30303M1027", "메타 플랫폼스"),
    Stock("AVGO", "브로드컴", "US", "US11135F1012"),
    Stock("TSM", "TSMC ADR", "US", "US8740391003", "TSMC"),
    Stock("AMD", "AMD", "US", "US0079031078"),
    Stock("MU", "마이크론", "US", "US5951121038"),
    Stock("INTC", "인텔", "US", "US4581401001"),
    Stock("NFLX", "넷플릭스", "US", "US64110L1061"),
    Stock("IONQ", "아이온큐", "US", "US46222L1089"),
]

# 국내 후보군. 소액주주 보유금액이 클 수 있는 대형주·다수주주 종목을 넓게 잡고,
# DART 수치로 다시 줄을 세웁니다. 후보에 없는 종목은 순위에 들 수 없으므로
# 이 목록 자체가 추정의 한계이며 대시보드에도 표시합니다.
KR_CANDIDATES = [
    Stock("005930.KS", "삼성전자", "KR"),
    Stock("000660.KS", "SK하이닉스", "KR"),
    Stock("005380.KS", "현대차", "KR"),
    Stock("000270.KS", "기아", "KR"),
    Stock("373220.KS", "LG에너지솔루션", "KR"),
    Stock("207940.KS", "삼성바이오로직스", "KR"),
    Stock("034020.KS", "두산에너빌리티", "KR"),
    Stock("035420.KS", "NAVER", "KR", "", "네이버"),
    Stock("035720.KS", "카카오", "KR"),
    Stock("066570.KS", "LG전자", "KR"),
    Stock("005490.KS", "POSCO홀딩스", "KR", "", "포스코홀딩스"),
    Stock("068270.KS", "셀트리온", "KR"),
    Stock("012450.KS", "한화에어로스페이스", "KR"),
    Stock("105560.KS", "KB금융", "KR"),
    Stock("055550.KS", "신한지주", "KR"),
    Stock("006400.KS", "삼성SDI", "KR"),
    Stock("051910.KS", "LG화학", "KR"),
    Stock("009150.KS", "삼성전기", "KR"),
    Stock("402340.KS", "SK스퀘어", "KR"),
    Stock("329180.KS", "HD현대중공업", "KR"),
    Stock("012330.KS", "현대모비스", "KR"),
    Stock("028260.KS", "삼성물산", "KR"),
    Stock("015760.KS", "한국전력", "KR"),
    Stock("042660.KS", "한화오션", "KR"),
    Stock("032830.KS", "삼성생명", "KR"),
    Stock("034730.KS", "SK", "KR", "", "SK㈜"),
    Stock("086790.KS", "하나금융지주", "KR"),
    Stock("267260.KS", "HD현대일렉트릭", "KR"),
    Stock("298040.KS", "효성중공업", "KR"),
    Stock("011070.KS", "LG이노텍", "KR"),
    Stock("009540.KS", "HD한국조선해양", "KR"),
    Stock("042700.KS", "한미반도체", "KR"),
    Stock("086520.KQ", "에코프로", "KR"),
    Stock("247540.KQ", "에코프로비엠", "KR"),
]

STOCKS = {s.symbol: s for s in US_CANDIDATES + KR_CANDIDATES}
BY_ISIN = {s.isin: s for s in US_CANDIDATES}
TOP_N = 5

# --- 분석 파라미터 --------------------------------------------------------
EVENT_Z = 2.5            # 직전 60거래일 변동성 대비 몇 배 움직이면 급등락으로 볼지
EVENT_MIN_RETURN = 0.03  # 저변동 구간의 잡음을 막는 최소 등락률
EVENT_VOL_WINDOW = 60

FORECAST_HORIZON = 20    # 머신러닝 모델이 예측하는 기간(거래일)
LONG_RUN_RETURN = 0.07   # 중립 시나리오의 연 성장률 "가정". 화면에서 바꿀 수 있음
DRIFT_WEIGHT = 0.2       # 종목의 과거 추세를 반영하는 비중(나머지는 위 가정)
SCENARIO_QUANTILES = {"비관": 0.15, "중립": 0.50, "낙관": 0.85}
N_PATHS = 4000
BLOCK_SIZE = 20

# --- 비용·세금 (2026년 기준, 화면에서 변경 가능) -----------------------------
KR_SELL_TAX = 0.0020     # 코스피 0.05%+농특세 0.15%, 코스닥 0.20%
US_GAIN_TAX = 0.22       # 해외주식 양도소득세(지방세 포함)
US_GAIN_DEDUCTION = 2_500_000
DEFAULT_FEE = {"US": 0.0010, "KR": 0.00015}
