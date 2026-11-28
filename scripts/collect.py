"""스윙 레이더 — 실적 발표 후 추세 신호 수집 (GitHub Actions)

검증된 규칙 (2016~2026 실적 발표 2만여 건 백테스트):
  실적 발표 반응일에 +3% 이상 상승 마감, EPS 예상치 상회, 거래량 평소 2배 이상,
  당일 고가 쪽(하루 범위의 위쪽 절반)에서 마감, 발표 분기 매출 1년 전보다 +10% 이상
  → 반응일 종가에 사서 20거래일(약 4주) 보유

만드는 파일 (docs/data/):
  signals.json  최근 60거래일 안의 신호와 진행 상황
  upcoming.json 앞으로 2주 실적 발표 예정 종목
  live.json     프리·장중·애프터마켓 현재가
  stats.json    규칙의 과거 성과 (연도별·강도별)
  updated.json
"""
import gzip
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
import lib as L  # noqa: E402

RULE = {"r0": 3, "sur": 0, "vr": 2, "clv": 0.5, "rev": 10}
# 손절(-15%) 종목의 공통점 = 실적 발표 전 하락 추세 → 제외
EXCL = {"ma50": -10, "pre20": -10, "hi52": -20}
HOLD = 20


def passes(ev):
    return (ev["r0"] >= RULE["r0"] and ev["sur"] is not None and ev["sur"] > RULE["sur"]
            and ev["vr"] is not None and ev["vr"] >= RULE["vr"]
            and ev["clv"] is not None and ev["clv"] >= RULE["clv"]
            and ev["rev"] is not None and ev["rev"] >= RULE["rev"]
            and ev["ma50"] > EXCL["ma50"] and ev["pre20"] > EXCL["pre20"] and ev["hi52"] > EXCL["hi52"])


def strength(ev):
    """급등 점수 0~6 (4주 안에 +15% 넘게 오른 종목들의 공통점):
    변동성 큼(60일 연 35%↑), 반응일 +10%↑, 매출 성장 30%↑, EPS 서프라이즈 20%↑, 거래량 5배↑, 6개월 +50%↑"""
    return int((ev.get("vol60") or 0) >= 35) + int(ev["r0"] >= 10) + int((ev["rev"] or 0) >= 30) + \
        int((ev["sur"] or 0) >= 20) + int((ev["vr"] or 0) >= 5) + int((ev.get("mo6") or 0) >= 50)


def earnings(sym):
    import yfinance as yf
    ed = None
    for i in range(3):  # 가끔 실패하면 잠시 쉬고 다시
        try:
            ed = yf.Ticker(sym.replace(".", "-")).get_earnings_dates(limit=8)
            break
        except Exception as e:
            if i == 2:
                print("earn fail", sym, e)
                return sym, []
            time.sleep(3 * (i + 1))
    out = []
    if ed is None or ed.empty:
        return sym, out
    for ts, row in ed.iterrows():
        ts = ts.tz_convert("America/New_York")
        rep, est, sur = row.get("Reported EPS"), row.get("EPS Estimate"), row.get("Surprise(%)")
        out.append({"d": ts.strftime("%Y-%m-%d"), "h": ts.hour,
                    "est": None if est != est else float(est),
                    "rep": None if rep != rep else float(rep),
                    "sur": None if sur != sur else float(sur)})
    return sym, out


def revenue_growth(cik, report_date):
    import pandas as pd
    try:
        facts = json.loads(L.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"))
    except Exception as e:
        print("sec fail", cik, e)
        return None, None
    rq = L.quarterly_series(facts, L.REV_TAGS)
    keys = sorted(rq)
    dt = pd.Timestamp(report_date)
    qe = [k for k in keys if k <= report_date and (dt - pd.Timestamp(k)).days <= 100]
    if not qe:
        return None, None
    cur = qe[-1]
    prev = [k for k in keys if 330 < (pd.Timestamp(cur) - pd.Timestamp(k)).days < 400]
    if not prev or not rq[prev[-1]] or rq[prev[-1]] <= 0:
        return None, cur
    return round((rq[cur] / rq[prev[-1]] - 1) * 100, 1), cur


def company_news(name, sym, since):
    items = []
    today = date.today()
    for it in L.google_news(f'"{L._short_name(name)}" earnings stock', since,
                            (today + timedelta(days=1)).isoformat(), "en"):
        if L._relevant(it["t"], sym, name) and all(it["t"] != x["t"] for x in items):
            items.append(it)
        if len(items) >= 4:
            break
    return items


# ---------- 급락 반등 (1주 단기) ----------
REB = {"r20": -0.30, "r5": -0.10, "down": 3, "atr": 0.06, "hold": 5}


def rebound_scan(final):
    """20일 -30%↓, 5일 -10%↓, 3일 연속 하락, 변동성(ATR) 6%↑ 종목 → 그날 종가 무렵 매수, 5거래일 뒤 종가 매도.
    장중에는 오늘 현재가를 종가로 보고 '예비 신호'를 만든다."""
    import numpy as np
    import pandas as pd
    import yfinance as yf
    meta = L.constituents()
    ymap = {s: s.replace(".", "-") for s in meta}
    raw = yf.download(list(ymap.values()), period="4mo", auto_adjust=True, progress=False, threads=True)
    H, Lo, C = raw["High"], raw["Low"], raw["Close"]
    dates = C.index
    pc = C.shift(1)
    tr = pd.concat([H - Lo, (H - pc).abs(), (Lo - pc).abs()]).groupby(level=0).max()
    atrp = tr.rolling(20).mean() / C
    down = (C < pc)
    sig_now = (C / C.shift(20) - 1 <= REB["r20"]) & (C / C.shift(5) - 1 <= REB["r5"]) & \
        down & down.shift(1) & down.shift(2) & (atrp >= REB["atr"])
    from zoneinfo import ZoneInfo
    now_et = datetime.now(ZoneInfo("America/New_York"))
    hm = now_et.hour * 60 + now_et.minute
    is_open = now_et.weekday() < 5 and 570 <= hm < 960 and dates[-1].date() == now_et.date()
    old = L.load("rebound.json", {"hist": []})
    hist = {(h["s"], h["d"]): h for h in old.get("hist", []) if not h.get("prov")}
    cur = []
    for i in range(max(0, len(dates) - 15), len(dates)):
        day = dates[i].strftime("%Y-%m-%d")
        last = i == len(dates) - 1
        for s, y in ymap.items():
            if y not in C.columns or not bool(sig_now[y].iloc[i]):
                continue
            e = {"s": s, "n": meta[s]["n"], "sec": meta[s]["s"], "d": day, "entry": round(float(C[y].iloc[i]), 2),
                 "r20": round(float(C[y].iloc[i] / C[y].iloc[i - 20] - 1) * 100, 1),
                 "r5": round(float(C[y].iloc[i] / C[y].iloc[i - 5] - 1) * 100, 1),
                 "atr": round(float(atrp[y].iloc[i]) * 100, 1),
                 "ma60": round(float(C[y].iloc[i] / C[y].iloc[i - 60:i + 1].mean() - 1) * 100, 1),
                 "exit": (dates[i] + pd.tseries.offsets.BDay(REB["hold"])).strftime("%Y-%m-%d"),
                 "prov": bool(last and is_open and not final)}
            j = i + REB["hold"]
            if j < len(dates) and C[y].iloc[j] == C[y].iloc[j] and C[y].iloc[i] == C[y].iloc[i]:
                e["ret5"] = round(float(C[y].iloc[j] / C[y].iloc[i] - 1) * 100, 2)
            if e["entry"] != e["entry"]:
                continue
            e["now"] = round(float(C[y].dropna().iloc[-1]), 2)
            hist[(s, day)] = e
    hl = sorted(hist.values(), key=lambda x: (x["d"], x["s"]), reverse=True)[:200]
    L.save("rebound.json", {"hist": hl, "asof": dates[-1].strftime("%Y-%m-%d"),
                            "t": datetime.now(timezone.utc).isoformat(timespec="minutes"), "final": final})
    print("rebound", sum(1 for h in hl if h["d"] == dates[-1].strftime("%Y-%m-%d")))


def stats():
    """research/swing_events.json.gz 로 규칙의 과거 성과 요약"""
    import numpy as np
    import pandas as pd
    path = os.path.join(os.path.dirname(__file__), "..", "research", "swing_events.json.gz")
    d = pd.DataFrame(json.load(gzip.open(path, "rt")))
    m = (d.r0 >= RULE["r0"]) & (d.sur > RULE["sur"]) & (d.vr >= RULE["vr"]) & (d.clv >= RULE["clv"]) & (d.rev >= RULE["rev"])
    before = d[m]
    m &= (d.ma50 > EXCL["ma50"]) & (d.pre20 > EXCL["pre20"]) & (d.hi52 > EXCL["hi52"])
    x = d[m].copy()
    x["yr"] = x.d.str[:4]
    x = x.dropna(subset=["f20"])
    x["st"] = (x.vol60 >= 35).astype(int) + (x.r0 >= 10).astype(int) + (x.rev >= 30).astype(int) + \
        (x.sur >= 20).astype(int) + (x.vr >= 5).astype(int) + (x.mo6 >= 50).astype(int)
    x["sb"] = x.st.clip(upper=3)  # 0 / 1 / 2 / 3이상
    def summ(g):
        return {"n": int(len(g)), "f10": round(float(g.f10.mean()), 2), "f20": round(float(g.f20.mean()), 2),
                "w20": round(float((g.f20 > 0).mean()) * 100), "f40": round(float(g.f40.mean()), 2),
                "w40": round(float((g.f40 > 0).mean()) * 100), "ex20": round(float((g.f20 - g.m20).mean()), 2),
                "dd20": round(float(g.dd20.median()), 1), "stop": round(float((g.dd20 <= -15).mean()) * 100, 1),
                "big": round(float((g.mx20 >= 15).mean()) * 100) if "mx20" in g else None,
                "r20s": round(float(np.where(g.dd20 <= -15, -15, g.f20).mean()), 2)}
    allev = {"n": int(len(d)), "f20": round(float(d.f20.mean()), 2), "w20": round(float((d.f20 > 0).mean()) * 100)}
    out = {"rule": RULE, "excl": EXCL, "hold": HOLD, "all": summ(x), "base": allev, "before": summ(before),
           "years": {y: summ(g) for y, g in x.groupby("yr")},
           "strength": {str(int(k)): summ(g) for k, g in x.groupby("sb")},
           "atleast": {str(k): summ(x[x.st >= k]) for k in range(4)},
           "range": [d.d.min(), d.d.max()]}
    L.save("stats.json", out)


def main():
    import numpy as np
    import pandas as pd
    import yfinance as yf
    steps = sys.argv[1:] or ["full"]
    meta = L.constituents()
    syms = list(meta)
    ymap = {s: s.replace(".", "-") for s in syms}

    if "live" in steps or "full" in steps:
        try:
            L.live_quotes(syms)
        except Exception as e:
            print("live fail", e)
    try:
        rebound_scan(final="full" in steps)
    except Exception as e:
        print("rebound fail", e)
    if "full" not in steps:
        L.save("updated.json", {"t": datetime.now(timezone.utc).isoformat(timespec="minutes")})
        return

    raw = yf.download(list(ymap.values()) + ["^GSPC"], period="2y", auto_adjust=True, progress=False, threads=True)
    O, H, Lo, Cl, V = (raw[k] for k in ["Open", "High", "Low", "Close", "Volume"])
    spx = Cl["^GSPC"]
    dates = Cl.index
    today = date.today()

    with ThreadPoolExecutor(6) as ex:
        earn = dict(ex.map(earnings, syms))

    old = {(x["s"], x["d0"]): x for x in L.load("signals.json", {"sig": []})["sig"]}
    sig, upcoming = [], []
    cutoff = dates[max(0, len(dates) - 61)]
    for s in syms:
        y = ymap[s]
        for e in earn.get(s, []):
            dt = pd.Timestamp(e["d"])
            if e["rep"] is None:  # 발표 예정
                if today <= dt.date() <= today + timedelta(days=14):
                    upcoming.append({"s": s, "n": meta[s]["n"], "sec": meta[s]["s"], "d": e["d"],
                                     "when": "장 시작 전" if e["h"] < 12 else "장 마감 후", "est": e["est"]})
                continue
            if y not in Cl.columns:
                continue
            i0 = int(dates.searchsorted(dt + (pd.Timedelta(days=1) if e["h"] >= 12 else pd.Timedelta(0))))
            if i0 >= len(dates) or dates[i0] < cutoff or i0 < 252:
                continue
            c, o, h, lo, v = Cl[y], O[y], H[y], Lo[y], V[y]
            if np.isnan(c.iloc[i0]) or np.isnan(c.iloc[i0 - 1]):
                continue
            pc, c0 = c.iloc[i0 - 1], c.iloc[i0]
            rng = h.iloc[i0] - lo.iloc[i0]
            vol20 = v.iloc[i0 - 20:i0].mean()
            ev = {"s": s, "d0": dates[i0].strftime("%Y-%m-%d"), "rep_d": e["d"],
                  "sur": e["sur"], "eps": e["rep"], "est": e["est"],
                  "gap": round(float(o.iloc[i0] / pc - 1) * 100, 2), "r0": round(float(c0 / pc - 1) * 100, 2),
                  "clv": round(float((c0 - lo.iloc[i0]) / rng), 2) if rng > 0 else None,
                  "vr": round(float(v.iloc[i0] / vol20), 2) if vol20 > 0 else None,
                  "hi52": round(float(c0 / c.iloc[i0 - 252:i0 + 1].max() - 1) * 100, 1),
                  "ma50": round(float(pc / c.iloc[i0 - 50:i0].mean() - 1) * 100, 1),
                  "pre20": round(float(pc / c.iloc[i0 - 21] - 1) * 100, 1),
                  "vol60": round(float(c.iloc[i0 - 61:i0].pct_change().std() * (252 ** 0.5) * 100), 1),
                  "mo6": round(float(pc / c.iloc[i0 - 126] - 1) * 100, 1),
                  "entry": round(float(c0), 2), "low0": round(float(lo.iloc[i0]), 2)}
            # 매출 성장은 반응이 큰 이벤트만 SEC에서 확인 (요청 수 줄이기)
            prev = old.get((s, ev["d0"]))
            if prev and prev.get("rev") is not None:
                ev["rev"], ev["q"] = prev["rev"], prev.get("q")
            elif ev["r0"] >= RULE["r0"] and (ev["vr"] or 0) >= RULE["vr"] and meta[s].get("cik"):
                ev["rev"], ev["q"] = revenue_growth(meta[s]["cik"], e["d"])
                time.sleep(0.12)
            else:
                ev["rev"], ev["q"] = None, None
            if not passes(ev):
                continue
            ev["st"] = strength(ev)
            held = len(dates) - 1 - i0
            ev["held"] = held
            ev["px"] = round(float(c.dropna().iloc[-1]), 2)
            ev["ret"] = round(float(ev["px"] / c0 - 1) * 100, 2)
            ev["spx"] = round(float(spx.iloc[-1] / spx.iloc[i0] - 1) * 100, 2)
            ev["exit20"] = (dates[i0] + pd.tseries.offsets.BDay(HOLD)).strftime("%Y-%m-%d")
            ev["exit40"] = (dates[i0] + pd.tseries.offsets.BDay(40)).strftime("%Y-%m-%d")
            if held >= HOLD:
                j = i0 + HOLD
                ev["ret20"] = round(float(c.iloc[j] / c0 - 1) * 100, 2)
            ev["n"], ev["sec"], ev["i"] = meta[s]["n"], meta[s]["s"], meta[s]["i"]
            ev["news"] = prev.get("news") if prev and prev.get("news") else None
            sig.append(ev)

    # 신호 종목 뉴스 (새 신호만), 영어 → 한국어
    for ev in sig:
        if ev["news"] is None:
            since = (pd.Timestamp(ev["rep_d"]) - pd.Timedelta(days=2)).strftime("%Y-%m-%d")
            ev["news"] = company_news(ev["n"], ev["s"], since)
            todo = [n for n in ev["news"] if not n.get("k")]
            for n, k in zip(todo, L.translate_many([n["t"] for n in todo])):
                n["k"] = k
            time.sleep(1)
    sig.sort(key=lambda x: (x["held"], -x["st"], -x["r0"]))
    upcoming.sort(key=lambda x: x["d"])
    L.save("signals.json", {"sig": sig, "asof": dates[-1].strftime("%Y-%m-%d")})
    L.save("upcoming.json", upcoming)
    try:
        stats()
    except Exception as e:
        print("stats fail", e)
    L.save("updated.json", {"t": datetime.now(timezone.utc).isoformat(timespec="minutes")})
    print("signals", len(sig), "upcoming", len(upcoming))


if __name__ == "__main__":
    main()
