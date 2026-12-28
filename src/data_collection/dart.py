"""금융감독원 Open DART API: 고유번호, 소액주주 현황, 공시 목록, 주요 재무."""
from __future__ import annotations

import io
import json
import zipfile
from xml.etree import ElementTree

import pandas as pd
import requests

from config import settings

BASE = "https://opendart.fss.or.kr/api"
# (보고서 코드, 이름, 기준 월일). 최신 보고서부터 찾습니다.
REPORTS = [("11014", "3분기보고서", "09-30"), ("11012", "반기보고서", "06-30"),
           ("11011", "사업보고서", "12-31")]


class DartError(RuntimeError):
    pass


def _get(path: str, **params) -> dict:
    if not settings.DART_API_KEY:
        raise DartError("DART_API_KEY 가 .env 에 없습니다")
    try:
        r = requests.get(f"{BASE}/{path}", params={"crtfc_key": settings.DART_API_KEY, **params},
                         timeout=20)
        r.raise_for_status()
    except requests.RequestException as exc:
        # 예외 메시지의 URL 에 인증키가 들어 있어 종류만 남깁니다.
        raise DartError(f"DART 요청 실패: {path} ({type(exc).__name__})") from None
    if path.endswith(".xml"):
        return {"content": r.content}
    data = r.json()
    if data.get("status") == "013":   # 조회된 데이터 없음
        return {"list": []}
    if data.get("status") != "000":
        raise DartError(f"DART 오류 {data.get('status')}: {data.get('message')}")
    return data


def corp_codes() -> dict[str, str]:
    """종목코드 → DART 고유번호. 한 번 받아 캐시합니다."""
    cache = settings.PROCESSED_DIR / "dart_corp_codes.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    content = _get("corpCode.xml")["content"]
    if not content.startswith(b"PK"):
        raise DartError("고유번호 파일을 받지 못했습니다. 인증키를 확인하세요.")
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        root = ElementTree.fromstring(zf.read(zf.namelist()[0]))
    codes = {(e.findtext("stock_code") or "").strip(): e.findtext("corp_code")
             for e in root.iter("list")}
    codes.pop("", None)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(codes), encoding="utf-8")
    return codes


def save_raw(name: str, payload: dict) -> None:
    """DART 응답 원본을 data/raw/dart 에 남깁니다. 응답에는 인증키가 들어 있지 않습니다."""
    folder = settings.RAW_DIR / "dart"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                         encoding="utf-8")


def number(text) -> float:
    cleaned = str(text or "").replace(",", "").replace("%", "").strip()
    try:
        return float(cleaned)
    except ValueError:        # DART 는 값이 없으면 '-' 를 보냅니다.
        return float("nan")


def parse_minority(payload: dict, symbol: str, report: str, fallback_date: str) -> dict | None:
    rows = [r for r in payload.get("list", []) if number(r.get("hold_stock_co")) > 0]
    if not rows:
        return None
    row = next((r for r in rows if "소액주주" in str(r.get("se", ""))), rows[0])
    return {"symbol": symbol, "stlm_dt": str(row.get("stlm_dt") or fallback_date)[:10],
            "holders": number(row.get("shrholdr_co")), "shares": number(row.get("hold_stock_co")),
            "rate": number(row.get("hold_stock_rate")),
            "total_shares": number(row.get("stock_tot_co")), "report": report}


def parse_share_classes(payload: dict) -> dict:
    """주식의 총수 현황에서 보통주와 우선주의 발행·유통 주식 수를 읽습니다."""
    out = {"common": [], "preferred": 0.0}
    for row in payload.get("list", []):
        kind = str(row.get("se", "")).replace(" ", "")
        issued, floating = number(row.get("istc_totqy")), number(row.get("distb_stock_co"))
        # 보통주 대신 '의결권 있는 주식' 으로 적는 회사도 있습니다(SK, 셀트리온).
        if ("우선" in kind or "의결권없는" in kind) and issued > 0:
            out["preferred"] += issued
        elif ("보통" in kind or "의결권있는" in kind) and issued > 0:
            out["common"] = [n for n in (issued, floating) if n > 0]
    return out


def common_only(row: dict, classes: dict) -> dict:
    """소액주주 주식 수에 우선주가 섞였으면 빼고 보통주만 남깁니다.

    회사마다 총발행주식 수에 우선주를 넣기도 빼기도 합니다. 섞인 경우 DART 는 소액주주의
    보통주·우선주 내역을 따로 주지 않으므로, 우선주를 모두 소액주주가 가졌다고 보고 뺍니다.
    보통주 보유량의 '최솟값'이라 보유금액을 부풀리지 않습니다.
    """
    out = {**row, "reported_shares": row["shares"], "note": ""}
    if not classes["common"]:
        out["note"] = "보통주·우선주 구분을 확인하지 못함"
        return out
    # 자기주식을 뺀 수를 적는 회사도 있어 1% 까지는 같은 값으로 봅니다.
    includes_preferred = (classes["preferred"] > 0
                          and row["total_shares"] > max(classes["common"]) * 1.01)
    if includes_preferred:
        out["shares"] = max(row["shares"] - classes["preferred"], 0.0)
        out["note"] = "우선주 포함 수치라 우선주 발행량을 빼고 계산(최솟값)"
    return out


def recent_reports(today: pd.Timestamp) -> list[tuple[int, str, str, str]]:
    """최근 2년 안에 결산일이 지난 보고서 (연도, 코드, 이름, 결산일). 최신순입니다.

    연도로만 자르면 해가 바뀌자마자 직전 사업보고서가 빠져, 그 자료를 대신 쓰던 회사가 순위에서 사라집니다.
    """
    found = [(y, code, name, f"{y}-{month_day}") for y in range(today.year, today.year - 3, -1)
             for code, name, month_day in REPORTS]
    found = [r for r in found if today - pd.DateOffset(years=2) <= pd.Timestamp(r[3]) < today]
    return sorted(found, key=lambda r: r[3], reverse=True)


def fetch_minority(symbol: str, corp_code: str, today: pd.Timestamp) -> list[dict]:
    """최근 2년 보고서에 있는 소액주주 자료를 모두 돌려줍니다."""
    found = []
    for y, code, name, settled in recent_reports(today):
        payload = _get("mrhlSttus.json", corp_code=corp_code, bsns_year=str(y), reprt_code=code)
        row = parse_minority(payload, symbol, f"{y} {name}", settled)
        if row:
            totals = _get("stockTotqySttus.json", corp_code=corp_code, bsns_year=str(y),
                          reprt_code=code)
            save_raw(f"{symbol}_{y}_{code}", {"mrhlSttus": payload, "stockTotqySttus": totals})
            found.append(common_only(row, parse_share_classes(totals)))
    return found


def add_values(rows: list[dict], prices: pd.DataFrame) -> pd.DataFrame:
    """결산 기준일(휴장이면 직전 거래일) 종가를 붙여 보유금액을 추정합니다.

    종가는 분할 조정값이므로 결산일 이후 액면분할이 있었다면 주식 수와 어긋납니다.
    이 경우는 자동으로 걸러지지 않으므로 README 의 한계 항목에 적어 두었습니다.
    """
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["close"] = [prices["close"].asof(pd.Timestamp(d)) for d in df["stlm_dt"]]
    df["value"] = df["shares"] * df["close"]
    return df


def fetch_disclosures(corp_code: str, start: str, end: str) -> pd.DataFrame:
    rows, page = [], 1
    while True:
        data = _get("list.json", corp_code=corp_code, bgn_de=start.replace("-", ""),
                    end_de=end.replace("-", ""), page_no=page, page_count=100)
        rows += data.get("list", [])
        if page >= int(data.get("total_page", 1)):
            break
        page += 1
    return pd.DataFrame([{
        "published": pd.Timestamp(r["rcept_dt"]).strftime("%Y-%m-%d"),
        "title": r["report_nm"].strip(), "publisher": f"DART · {r['flr_nm']}",
        "link": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={r['rcept_no']}", "kind": "공시",
    } for r in rows], columns=["published", "title", "publisher", "link", "kind"])
