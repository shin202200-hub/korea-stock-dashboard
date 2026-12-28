# TECH_SPEC: 기술스택과 프로그램 구조

## 1. 데이터가 흐르는 길

```
수집 (src/data_collection)   인터넷에서 원자료를 받는다
  ↓  원본 저장: data/raw
정제 (src/data_processing)   날짜 정렬, 중복·빈 가격 제거, 지표 계산
  ↓  data/database/stocks.db (SQLite), data/processed (Parquet)
분석 (src/analysis, src/prediction, src/simulation)
  ↓  계산 결과 (pandas DataFrame)
화면 (src/visualization → dashboard)
```

노트북에서 하던 `read_csv → 전처리 → 분석 → 그래프`와 같은 순서를 폴더로 나눈 것이다.
화면은 인터넷에 접속하지 않고 SQLite만 읽는다. '자료 갱신' 화면의 버튼만 수집 프로그램을 따로 실행한다. 그래서 빠르게 열리고, 출처 사이트가 멈춰도 볼 수 있다.

## 2. 파일별 역할

| 파일 | 역할 |
|---|---|
| `main.py` | 화면 7개를 묶는 시작점 |
| `config/settings.py` | 기간, 종목 후보, 기준값, 세율. 숫자를 바꿀 때 여기만 고친다 |
| `src/pipeline.py` | 수집 순서를 정하는 명령 `all`, `details`, `seibro`, `krx` |
| `src/updater.py` | 갱신 버튼이 `src/pipeline.py`를 별도 프로그램으로 실행하고 진행률을 읽는다 |
| `src/public_data.py` | 공개용 데이터베이스(실제 순위 + 가상 시세) 만들기 |
| `src/storage.py` | SQLite 표 정의와 읽기·쓰기, 원본·가공 파일 저장 |
| `src/data_collection/us_stock.py`, `kr_stock.py` | 미국·국내 시세, KRX 순매수 파일 |
| `src/data_collection/dart.py` | DART 고유번호, 소액주주, 주식 총수, 공시 |
| `src/data_collection/holdings.py` | 미국·국내 TOP 5 선정 |
| `src/data_collection/news.py`, `macro.py`, `fundamentals.py` | 뉴스·SEC 공시, 금리·환율, 분기 실적 |
| `src/data_processing/cleaning.py`, `indicators.py` | 정제와 품질 점검, 기술적 지표 |
| `src/analysis/returns.py`, `volatility.py`, `factors.py` | 수익률, 급등·급락, 변동 요인 |
| `src/prediction/` | 입력값, 단순 예측, Random Forest, 검증, 시나리오 |
| `src/simulation/investment.py` | 분할매수, 비용·세금, 과거 재현 |
| `src/visualization/charts.py` | Plotly 차트 |
| `src/visualization/tradingview.py` | 공개용 실제 주가 차트(TradingView 위젯) 삽입 코드 |
| `dashboard/` | 화면별 배치. 계산은 하지 않고 위 함수를 부른다 |

## 3. 기술스택과 이유

| 기술 | 쓰는 이유 |
|---|---|
| pandas, NumPy | 표 계산. `rolling`, `pct_change`, `groupby`가 분석의 대부분이다 |
| yfinance | 무료 미국 시세와 분기 실적. 실패하면 Yahoo 차트 API를 직접 부른다 |
| scikit-learn | Random Forest |
| Plotly | 점을 클릭할 수 있는 차트 |
| Streamlit | Python만으로 만드는 웹 화면 |
| SQLite | 설치가 필요 없는 파일형 데이터베이스 |
| Parquet (pyarrow) | 자료형을 유지하는 가공 데이터 저장 |

**pykrx는 넣지 않았다.** pykrx 1.2.10은 `pandas<3.0`을 요구하는데 `1_eda`에는 pandas 3.1.2가 있다.
설치하면 기존 환경의 pandas가 바뀌므로, 국내 시세는 네이버 금융 차트에서 직접 받는다.

확인한 환경: Python 3.14.11, pandas 3.1.2, NumPy 2.5.5

## 4. 핵심 계산

### 급등·급락
하루 수익률이 **직전 60거래일 표준편차의 2.5배**를 넘고 **3% 이상**이면 표시한다.
`rolling(60).std().shift(1)`의 `shift(1)`이 오늘 값을 빼 준다. 오늘의 급등이 기준에 섞이면 스스로 평범해 보이기 때문이다.

### 국내 TOP 5
1. 후보 34종목의 DART 소액주주 주식 수를 결산일 기준 최근 2년치 받는다. 받지 못한 회사는 저장된 자료를 쓴다.
2. 총발행주식 수가 보통주 수보다 1% 넘게 크면 우선주가 섞인 것으로 보고 우선주 발행량을 뺀다(최솟값).
3. 종목의 3/4 이상이 보고한 가장 최근 결산일을 기준일로 정한다.
4. 그날 자료가 없는 회사는 1년 안의 직전 보고서 주식 수를 쓰고 비고에 남긴다.
5. 주식 수 × 기준일 종가로 순위를 매긴다.
6. 화면에서 "최신 주가"를 고르면 같은 주식 수에 가장 최근 종가를 곱해 다시 매긴다(`stored_kr_ranking`). 최신 거래일보다 7일 넘게 뒤처진 시세는 뺀다.

### 예측 모델 검증
- 20거래일 뒤 로그수익률을 맞힌다. 비교 대상은 "변동 없음"과 "과거 평균"이다.
- 과거로 학습하고 그다음 기간으로 시험하기를 반복한다(walk-forward). 무작위로 섞는 `train_test_split`은 미래로 과거를 맞히게 되어 쓰지 않는다.
- 학습과 시험 사이 20거래일은 버린다. 정답이 20거래일 뒤 가격이라 겹치기 때문이다.
- 오차 개선의 95% 구간이 0보다 클 때만 Random Forest를 시나리오에 반영한다.

### 2027년 시나리오
최근 5년 하루 수익률을 20일 묶음으로 다시 뽑아 경로 4,000개를 만든다. 날짜마다 하위 15%, 중간, 상위 15%가 비관·중립·낙관이다.
중립선의 기울기는 예측이 아니라 **가정**(연 7%에 종목 과거 추세 20% 혼합)이다.

### 투자 시뮬레이션
- 미국: 양도소득세 22%, 연 250만 원 공제. 국내: 매도 거래세 0.20%(2026년 세율).
- 과거 재현은 저가가 주문가에 닿으면 체결로 본다. 일봉으로는 하루 안의 순서를 알 수 없어 매도는 매수 다음 날부터 허용한다.
