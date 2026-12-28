# API_SPEC: API와 데이터 수집 명세

2026-12-28 기준. "확인"은 실제 응답으로 검사했다는 뜻이다.

| 자료 | 방식 | 준비물 | 확인 |
|---|---|---|---|
| 미국 보관금액 | SEIBro 화면 조회 후 파일 | 국내 접속 | 확인 (원본 화면 조회) |
| 소액주주 현황 | Open DART API | 인증키 | 확인 (개발 PC에서 수집) |
| 주식의 총수 | Open DART API | 인증키 | 확인 (개발 PC에서 수집) |
| 국내 공시 | Open DART API | 인증키 | 확인 (개발 PC에서 수집) |
| 국내 시세 | 네이버 금융 차트 | 없음 | 확인 |
| 미국 시세·실적·환율 | yfinance | 없음 | 확인 |
| 금리 | FRED CSV | 없음 | 확인 |
| 뉴스 | Google 뉴스 RSS | 없음 | 확인 |
| 미국 공시 | SEC EDGAR | 연락처 | **미확인** |
| 개인 순매수 | KRX CSV | KRX 로그인 | **미확인**, 합성 파일로만 검사 |

## 인증 정보
`.env`에만 저장하고 Git, 채팅, 화면 캡처에 넣지 않는다.

```
DART_API_KEY=발급받은 40자리 키
SEC_USER_AGENT=앱이름 연락받을이메일
```

공개용의 TradingView 위젯은 인증키가 필요 없다. [이용약관](https://www.tradingview.com/policies/)에 따라 TradingView 표시를 유지하고 상업적으로 쓰지 않는다.

DART 요청이 실패하면 오류 메시지에 주소를 남기지 않는다. 주소 안에 인증키가 들어 있기 때문이다.

## Open DART
기본 주소 `https://opendart.fss.or.kr/api`, 모든 요청에 `crtfc_key`(인증키)가 들어간다.

| 경로 | 용도 | 주요 인자 |
|---|---|---|
| `/corpCode.xml` | 종목코드 → DART 고유번호(ZIP) | |
| `/mrhlSttus.json` | 소액주주 현황 | corp_code, bsns_year, reprt_code |
| `/stockTotqySttus.json` | 보통주·우선주 발행 수 | corp_code, bsns_year, reprt_code |
| `/list.json` | 공시 목록 | corp_code, bgn_de, end_de, page_no |

- 보고서 코드: 11011 사업보고서, 11012 반기, 11013 1분기, 11014 3분기
- 주식의 총수의 `se`는 회사마다 "보통주/우선주" 또는 "의결권 있는/없는 주식"으로 적는다. 둘 다 읽는다.
- 상태 코드: `000` 정상, `013` 자료 없음(빈 목록으로 처리), 그 밖은 오류로 처리
- 문서: [소액주주 현황 등 정기보고서 주요정보](https://opendart.fss.or.kr/guide/main.do?apiGrpCd=DS002), [주식의 총수 현황](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS002&apiId=2020002)

## SEIBro
[종목별내역(주식TOP50)](https://seibro.or.kr/websquare/control.jsp?w2xPath=/IPORTAL/user/ovsSec/BIP_CNTS10013V.xml&menuNo=921)에서 **보관금액, 미국**을 골라 조회한다.

- 자동 수집은 하지 않는다. 해외 IP를 막고 있고 공개된 API 명세를 확인하지 못했다.
- 필요한 열: 종목코드(ISIN), 종목명, 보관금액
- ISIN으로 티커를 찾는다. 모르는 개별 기업이 5위 안에 오면 추측하지 않고 멈춘다.
- 공공데이터포털의 [외화증권예탁결제정보](https://www.data.go.kr/data/15043445/openapi.do)는 결제 현황만 있어 대신할 수 없다.

## KRX
[data.krx.co.kr](https://data.krx.co.kr/)에 로그인해 투자자별 거래실적(개별종목)을 일별추이·거래대금·순매수로 조회하고 CSV로 받는다. 필요한 열은 `일자`, `개인`이다.

## 그 밖의 주소

| 출처 | 주소 | 비고 |
|---|---|---|
| 네이버 금융 | `https://fchart.stock.naver.com/sise.nhn` | 공식 API가 아니어서 바뀔 수 있다. 실패하면 Yahoo를 쓴다 |
| Yahoo | yfinance, 실패 시 `query1.finance.yahoo.com/v8/finance/chart` | 비공식 |
| FRED | `https://fred.stlouisfed.org/graph/fredgraph.csv` | 인증키 불필요 |
| Google 뉴스 | `https://news.google.com/rss/search` | 사건 전날부터 이틀 뒤까지 최대 8건 |
| SEC | `https://data.sec.gov/submissions/CIK##########.json` | 연락처가 든 User-Agent 필수 |

## 오류 처리
한 출처가 실패해도 나머지는 계속 수집한다. 실패 내용은 `status` 표에 남고 '데이터 출처' 화면에 나온다. 뉴스와 DART 요청 사이에는 0.3초를 쉰다.
