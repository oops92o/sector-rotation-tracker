"""
텐배거 후보 SEC 공시·실적 감시 → sec.json

아침 브리핑 2번(종목별 요약)이 읽는 파일이에요. SA 메일이 놓친 공시나 실적 원문 숫자를 보충해요.
Trader Skill(Jakeschincariol/trader-skill)의 news(8-K)·analyst(분기 실적) 방식을 참고했어요.

자료 (모두 SEC 공개 API, 키 불필요. User-Agent에 연락처를 넣어야 해요)
  · 종목→CIK : https://www.sec.gov/files/company_tickers.json
  · 공시 목록 : https://data.sec.gov/submissions/CIK##########.json
  · 재무 숫자 : https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json

sec.json
  updated, tickers[] 각 항목:
    ticker, cik, name
    filings[]  : 최근 45일 주요 공시 (form, date=제출일, report=기준일, items=8-K 항목 번호, labels=한국어 뜻, url, new=최근 3일 안)
    form4_30d  : 최근 30일 내부자 거래 신고(Form 4) 건수 (매수·매도 구분은 원문 확인 필요)
    quarters[] : 최근 5개 분기 매출·영업이익·순이익·희석 EPS (end=분기 말, src=10-Q/10-K, q4_calc=연간−1~3분기로 계산한 값인지)
                 yoy_rev(전년 동기 대비 매출 %), opm(영업이익률 %), opm_chg(전년 동기 대비 %p)
  failed[]: 못 받은 종목과 오류 한 줄
"""
import json
import os
import time
from datetime import date, datetime, timedelta, timezone

import requests

TICKERS = ["DCTH", "ZETA", "PAYS"]
# SEC는 요청자 이름·이메일을 요구해요. 저장소 비밀값 SEC_USER_AGENT 로만 받고, 로그·파일에 절대 남기지 않아요.
UA = " ".join(os.environ.get("SEC_USER_AGENT", "").split())
OUT = "sec.json"
DAYS = 45
NEW_DAYS = 3
KEEP_FORMS = ("8-K", "8-K/A", "10-Q", "10-K", "10-Q/A", "10-K/A", "S-1", "S-3", "S-8", "424B",
              "SC 13D", "SC 13G", "SCHEDULE 13D", "SCHEDULE 13G", "DEF 14A", "6-K", "NT 10-Q", "NT 10-K")

ITEM_KO = {
    "1.01": "중요 계약 체결", "1.02": "중요 계약 종료", "1.03": "파산·회생",
    "2.01": "자산 인수·처분 완료", "2.02": "실적 발표", "2.03": "채무 발생", "2.04": "채무 조기상환 사유",
    "2.05": "구조조정 비용", "2.06": "자산 손상",
    "3.01": "상장 유지 요건 미달·이전", "3.02": "비등록 증권 발행", "3.03": "주주 권리 변경",
    "4.01": "감사인 변경", "4.02": "과거 재무제표 신뢰 불가",
    "5.01": "지배권 변경", "5.02": "임원·이사 변경/보수", "5.03": "정관 변경", "5.07": "주주총회 결과",
    "5.08": "주주 추천 이사 일정",
    "7.01": "공정공시(Reg FD)", "8.01": "기타 중요 사항", "9.01": "재무제표·첨부",
}
FORM_KO = {"10-Q": "분기보고서", "10-K": "연간보고서", "S-1": "증권신고서", "S-3": "일괄신고서(증자 준비)",
           "S-8": "임직원 주식보상 등록", "424B7": "기존 주주 보유분 매각용 설명서", "424B": "증권 발행 설명서(증자·채권)", "DEF 14A": "주총 위임장",
           "SC 13D": "5% 이상 보유(경영 참여)", "SC 13G": "5% 이상 보유(단순 투자)",
           "SCHEDULE 13D": "5% 이상 보유(경영 참여)", "SCHEDULE 13G": "5% 이상 보유(단순 투자)",
           "NT 10-Q": "분기보고서 제출 지연", "NT 10-K": "연간보고서 제출 지연", "6-K": "외국기업 수시공시"}

REV = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
       "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"]
OPI = ["OperatingIncomeLoss"]
NI = ["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"]
EPS = ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"]


def get(url):
    for attempt in range(4):
        try:
            r = requests.get(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip, deflate"}, timeout=30)
            if r.status_code == 200:
                return r.json()
            print(f"  {r.status_code} {url}")
        except Exception as e:
            print(f"  오류 {url}: {type(e).__name__}")
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"받지 못함: {url}")


def form_label(form):
    for k, v in FORM_KO.items():
        if form.upper().startswith(k):
            return v
    return ""


def filing_url(cik, acc, doc):
    """본문 링크. 대표 문서가 수수료표이거나 비어 있으면 공시 첫 화면(목록)으로 연결해요."""
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}"
    return f"{base}/{acc}-index.htm" if not doc or "filing_fees" in doc else f"{base}/{doc}"


def recent_filings(sub, cik, today):
    r = sub["filings"]["recent"]
    cut = (today - timedelta(days=DAYS)).isoformat()
    new_cut = (today - timedelta(days=NEW_DAYS)).isoformat()
    out, form4 = [], 0
    cut30 = (today - timedelta(days=30)).isoformat()
    for i, form in enumerate(r["form"]):
        d = r["filingDate"][i]
        if form == "4" and d >= cut30:
            form4 += 1
        if d < cut or not form.upper().startswith(KEEP_FORMS):
            continue
        acc = r["accessionNumber"][i]
        doc = r["primaryDocument"][i]
        items = [x.strip() for x in (r.get("items", [""] * len(r["form"]))[i] or "").split(",") if x.strip()]
        labels = [ITEM_KO.get(x, x) for x in items if x != "9.01"] or ([form_label(form)] if form_label(form) else [])
        out.append({"form": form, "date": d, "report": r["reportDate"][i] or None, "items": items,
                    "labels": labels, "desc": r.get("primaryDocDescription", [""] * len(r["form"]))[i] or "",
                    "url": filing_url(cik, acc, doc),
                    "new": d >= new_cut})
    return out, form4


def series(facts, names, unit_pref=("USD", "USD/shares")):
    """개념 이름 후보들을 모두 합쳐 (start, end) → (값, form, filed). 같은 기간은 가장 늦게 제출된 값.
    회사가 도중에 개념 이름을 바꾸는 경우(예: Revenues → RevenueFromContract…)가 있어 합쳐요."""
    g = facts.get("facts", {}).get("us-gaap", {})
    best = {}
    for n in names:
        if n not in g:
            continue
        units = g[n]["units"]
        u = next((x for x in unit_pref if x in units), None)
        if not u:
            continue
        for f in units[u]:
            if "start" not in f or f.get("form") not in ("10-Q", "10-K", "10-Q/A", "10-K/A"):
                continue
            k = (f["start"], f["end"])
            if k not in best or f["filed"] > best[k][2]:
                best[k] = (f["val"], f["form"], f["filed"])
    return best


def days_between(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def quarterly(best):
    """3개월 값 {분기말: (값, 출처, 계산여부)}. 4분기는 연간 − 같은 회계연도 1~3분기."""
    q = {e: (v, f, False) for (s, e), (v, f, _) in best.items() if 80 <= days_between(s, e) <= 100}
    for (s, e), (v, f, _) in best.items():
        if 350 <= days_between(s, e) <= 380 and e not in q:
            parts = [(ee, vv) for ee, (vv, _, _) in q.items() if s < ee < e]
            if len(parts) == 3:
                q[e] = (v - sum(vv for _, vv in parts), f, True)
    return q


def fundamentals(facts):
    rev = quarterly(series(facts, REV))
    opi = quarterly(series(facts, OPI))
    ni = quarterly(series(facts, NI))
    eps = quarterly(series(facts, EPS, ("USD/shares",)))
    ends = sorted(set(rev) | set(ni), reverse=True)[:5]
    rows = []
    for e in ends:
        row = {"end": e,
               "revenue": rev.get(e, (None,))[0], "op_income": opi.get(e, (None,))[0],
               "net_income": ni.get(e, (None,))[0],
               "eps_diluted": round(eps[e][0], 2) if e in eps else None,
               "src": (rev.get(e) or ni.get(e))[1],
               "q4_calc": bool((rev.get(e) or ni.get(e))[2])}
        if row["eps_diluted"] is not None and eps.get(e, (0, 0, False))[2]:
            row["eps_note"] = "연간−1~3분기 근삿값"
        # 전년 동기 (분기말 ±10일)
        prev = next((p for p in rev if abs(days_between(p, e) - 365) <= 10), None) if row["revenue"] else None
        if prev and rev[prev][0]:
            row["yoy_rev"] = round((row["revenue"] / rev[prev][0] - 1) * 100, 1)
        if row["revenue"] and row["op_income"] is not None:
            row["opm"] = round(row["op_income"] / row["revenue"] * 100, 1)
            if prev and prev in opi and rev[prev][0]:
                row["opm_chg"] = round(row["opm"] - opi[prev][0] / rev[prev][0] * 100, 1)
        rows.append(row)
    return rows


def main():
    if not UA:
        raise SystemExit("SEC_USER_AGENT 비밀값이 비어 있어요 (저장소 Settings → Secrets → Actions)")
    if not UA.isascii() or "@" not in UA:
        raise SystemExit("SEC_USER_AGENT 는 영문 이름과 이메일이어야 해요 (예: Hong Research 이메일)")
    print("SEC_USER_AGENT 확인됨 (값은 표시하지 않아요)")
    today = datetime.now(timezone.utc).date()
    out = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "days": DAYS,
           "new_days": NEW_DAYS, "tickers": [], "failed": []}
    try:
        cmap = {v["ticker"]: (str(v["cik_str"]).zfill(10), v["title"])
                for v in get("https://www.sec.gov/files/company_tickers.json").values()}
    except Exception as e:
        out["failed"] = [{"ticker": t, "error": str(e)[:120]} for t in TICKERS]
        json.dump(out, open(OUT, "w"), ensure_ascii=False, indent=1)
        raise
    for t in TICKERS:
        try:
            cik, name = cmap[t]
            sub = get(f"https://data.sec.gov/submissions/CIK{cik}.json")
            time.sleep(0.3)
            filings, form4 = recent_filings(sub, cik, today)
            facts = get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
            time.sleep(0.3)
            out["tickers"].append({"ticker": t, "cik": cik, "name": name, "filings": filings,
                                   "form4_30d": form4, "quarters": fundamentals(facts)})
            print(f"{t}: 공시 {len(filings)}건(새 {sum(f['new'] for f in filings)}) · Form4 {form4} · 분기 {len(out['tickers'][-1]['quarters'])}개")
        except Exception as e:
            out["failed"].append({"ticker": t, "error": str(e)[:120]})
            print(f"{t} 실패: {e}")
    json.dump(out, open(OUT, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
