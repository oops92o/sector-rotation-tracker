"""텐배거 후보 추세 데이터 → trend.json (아침 브리핑 2-1번이 읽음)"""
import json
from datetime import datetime, timezone
import yfinance as yf

TICKERS = ["DCTH", "ZETA", "PAYS"]
BENCH = "IWM"


def pct(a, b):
    return round((a / b - 1) * 100, 2)


def build(closes):
    """closes: {티커: 종가 리스트(오래된→최근), 날짜 리스트}"""
    out = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
           "bench": BENCH, "tickers": [], "failed": []}
    b = closes.get(BENCH)
    if not b or len(b["c"]) < 21:
        out["failed"] = TICKERS + [BENCH]
        return out
    bc = b["c"]
    out["asof"] = b["d"][-1]
    for t in TICKERS:
        s = closes.get(t)
        if not s or len(s["c"]) < 51:
            out["failed"].append(t)
            continue
        c = s["c"]
        ma20, ma50 = sum(c[-20:]) / 20, sum(c[-50:]) / 50
        hi = max(c[-252:])
        r5, r20 = pct(c[-1], c[-6]), pct(c[-1], c[-21])
        out["tickers"].append({
            "ticker": t, "asof": s["d"][-1], "close": round(c[-1], 2),
            "d1": pct(c[-1], c[-2]),
            "r5": r5, "r20": r20,
            "vs_bench_5": round(r5 - pct(bc[-1], bc[-6]), 2),
            "vs_bench_20": round(r20 - pct(bc[-1], bc[-21]), 2),
            "ma20": round(ma20, 2), "above_ma20": c[-1] > ma20,
            "ma50": round(ma50, 2), "above_ma50": c[-1] > ma50,
            "high_52w": round(hi, 2), "from_high_52w": pct(c[-1], hi),
            "spark20": [round(x, 2) for x in c[-20:]],
        })
    out["bench_r5"], out["bench_r20"] = pct(bc[-1], bc[-6]), pct(bc[-1], bc[-21])
    return out


def main():
    data = yf.download(TICKERS + [BENCH], period="1y", auto_adjust=False,
                       progress=False, threads=False)["Close"]
    closes = {}
    for t in TICKERS + [BENCH]:
        if t in data:
            s = data[t].dropna()
            closes[t] = {"c": [float(x) for x in s], "d": [str(i.date()) for i in s.index]}
    out = build(closes)
    with open("trend.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in out.items() if k != "tickers"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
