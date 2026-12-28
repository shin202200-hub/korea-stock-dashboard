# DATA_DICTIONARY: 데이터 항목과 정의

데이터베이스는 `data/database/stocks.db`이다. 날짜는 모두 `YYYY-MM-DD` 문자열이다.

## 종목 코드
미국은 티커(`TSLA`), 코스피는 `005930.KS`, 코스닥은 `086520.KQ` 형식이다.

## prices: 일별 시세 (시장 데이터)

| 열 | 뜻 | 단위 |
|---|---|---|
| symbol, date | 종목, 거래일 | |
| open, high, low, close | 시가, 고가, 저가, 종가 | 미국 달러, 국내 원 |
| volume | 거래량 | 주 |
| source | 출처 | |

Yahoo 시세는 분할과 배당을, 네이버 시세는 분할만 조정한 값이다. 국내 장이 끝나기 전의 오늘 가격은 저장하지 않는다.

## holdings: TOP 5

| 열 | 뜻 |
|---|---|
| market, rank | `US`/`KR`, 순위 |
| symbol, name | 종목 |
| value, currency | 미국: 보관금액(달러), 국내: 추정 보유금액(원) |
| as_of | 통계 기준일 |
| kind | 공식 집계 / 공식 자료 기반 추정 |
| source | 출처 |
| detail | 산출 근거(JSON). 국내는 주주 수, 주식 수, 비율, 결산일 종가와 금액, 최신 종가와 금액, 주식 수 기준일(`shares_as_of`), 보고서, 비고 |

## minority: DART 소액주주 현황

| 열 | DART 항목 | 뜻 |
|---|---|---|
| symbol, stlm_dt | stlm_dt | 종목, 결산 기준일 |
| holders | shrholdr_co | 소액주주 수(명) |
| shares | hold_stock_co | 계산에 쓰는 보통주 수. 우선주가 섞였으면 뺀 최솟값 |
| reported_shares | hold_stock_co | DART에 적힌 그대로의 주식 수 |
| rate | hold_stock_rate | 소액주주 보유 비율(%) |
| total_shares | stock_tot_co | 총발행 주식 수. 회사에 따라 우선주를 포함한다 |
| close | | 결산일(휴장이면 직전 거래일) 종가 |
| value | | shares × close |
| report, note | | 보고서 이름, 비고 |

DART의 소액주주는 지분이 1%에 못 미치는 주주다. 기관과 외국인도 들어갈 수 있어 **개인투자자 전체와 같지 않다.**

## macro: 금리와 환율 (시장 데이터)

| series | 뜻 | 단위 | 출처 |
|---|---|---|---|
| fed_funds | 미국 연준 목표금리 상단 | % | FRED DFEDTARU |
| us10y, us2y | 미국 국채 10년물, 2년물 금리 | % | FRED DGS10, DGS2 |
| usdkrw | 1달러의 원화 값 | 원 | Yahoo KRW=X |

## earnings: 분기 실적 (시장 데이터)
`period`는 분기 말이며 발표일이 아니다. `revenue` 매출, `operating_income` 영업이익, `net_income` 순이익, `eps` 희석 주당순이익.
금액 단위는 미국 달러, 국내 원이다.

## news: 급등·급락일의 뉴스와 공시
`event_date` 급등·급락일, `published` 게시일(뉴스는 한국 날짜), `title`, `publisher`, `link`, `kind`(뉴스/공시).
기사 본문은 저장하지 않는다. 날짜로 연결했을 뿐 원인으로 확인된 것은 아니다.

## flows: 개인 순매수 (공식 집계)
`individual_net`은 개인의 매수 금액에서 매도 금액을 뺀 값(원)이다. 보유금액이 아니다.

## status: 수집 기록
`dataset` 자료 이름, `ok` 성공 여부(1/0), `rows` 건수, `as_of` 자료 기준일, `message` 실패 이유, `collected_at` 수집 시각(UTC).

## 파일

| 위치 | 내용 |
|---|---|
| `data/public/stocks.db` | 공개용. 순위만 실제 자료이고 시세·환율·금리·실적은 난수로 만든 가상 값 |
| `data/raw/seibro_import_기준일.*` | '자료 갱신' 화면에 올린 SEIBro 원본 |
| `data/raw/seibro_us_holdings_20261224.csv` | SEIBro 화면의 상위 20개를 옮긴 원본 |
| `data/raw/prices/*.csv` | 받은 그대로의 시세 |
| `data/raw/dart/*.json` | DART 응답 원본(인증키 없음) |
| `data/processed/prices/*.parquet` | 지표를 계산한 시세 |

## 계산 지표

| 이름 | 정의 | pandas로 보면 |
|---|---|---|
| sma20/60/120/200 | 최근 N일 종가 평균 | `close.rolling(20).mean()` |
| bb_upper, bb_lower | 20일 평균 ± 표준편차 2배 | `rolling(20).std()` |
| rsi14 | 최근 상승폭의 비중(0~100). 70 이상 과매수, 30 이하 과매도로 흔히 본다 | `ewm(alpha=1/14)` |
| macd, macd_signal | 12일과 26일 지수평균의 차이, 그 9일 평균 | `ewm(span=12)` |
| atr14 | 하루 평균 변동폭 | |
| 연초 이후 수익률 | 최근 종가 ÷ 2025년 마지막 종가 − 1 | |
| 최대 낙폭 | 이전 최고가에서 가장 많이 떨어진 비율 | `close / close.cummax() - 1` |
| 연 변동성 | 하루 로그수익률 표준편차 × √252 | |
