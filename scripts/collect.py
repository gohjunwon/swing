"""스윙 레이더 — 실적 발표 후 추세 신호 수집 (GitHub Actions)

검증된 규칙 (2016~2026 실적 발표 2만여 건 백테스트):
  실적 발표 반응일에 +3% 이상 상승 마감, EPS 예상치 상회, 거래량 평소 2배 이상,
  당일 고가 쪽(하루 범위의 위쪽 절반)에서 마감, 발표 분기 매출 1년 전보다 +10% 이상
  → 반응일(매출 공시가 더 늦으면 공시 다음 거래일) 종가에 사서 20거래일(약 4주) 보유, 비상 손절
  사이트는 급등 점수(학습 기간만으로 정한 특징 개수) 3점 이상만 기본으로 보여 줌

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
# 2026-11 재검증(scripts/backtest.py): 그 시점 S&P 500 종목만 쓰고 학습 2016~2022 / 검증 2023~ 로 나눔.
# 예전 제외 조건(50일선 -10%·20일 -10%·52주 고가 -20%)은 학습 기간에서도 성과를 낮춰 뺐고,
# 손절은 -15% → -20%(비상용). 검증 기간: 전 규칙 평균 +0.95%·S&P 대비 -0.03%p → 새 규칙 +1.00%·+0.16%p
EXCL = {}
HOLD = 20
STOP = 20


def passes(ev):
    return (ev["r0"] >= RULE["r0"] and ev["sur"] is not None and ev["sur"] > RULE["sur"]
            and ev["vr"] is not None and ev["vr"] >= RULE["vr"]
            and ev["clv"] is not None and ev["clv"] >= RULE["clv"]
            and ev["rev"] is not None and ev["rev"] >= RULE["rev"]
            and all(ev[k] > v for k, v in EXCL.items()))


# 급등 점수 특징·문턱 — stats()가 학습 기간(2016~2022) 신호만으로 다시 정한 값(scripts/backtest.py derive_score)으로 바꿈.
# stats.json이 없을 때만 아래 기본값(처음 점수: 전체 기간을 보고 만든 것) 사용
SCORE = [{"f": "vol60", "t": 35}, {"f": "r0", "t": 10}, {"f": "rev", "t": 30},
         {"f": "sur", "t": 20}, {"f": "vr", "t": 5}, {"f": "mo6", "t": 50}]
PICK_K = 3  # 사이트 기본 목록은 급등 점수 3점 이상만
# 손절 줄이기 검증(scripts/risk_backtest.py → docs/data/risk.json)에서 채택된 경고:
# 진입가가 반응일 종가보다 +3% 넘게 높으면 '추격 매수' 경고 (학습에서 문턱 고르고, 검증에서 손절↓·평균↑ 확인)
CHASE_T = (L.load("risk.json", {}).get("warn") or {}).get("chase", 3.0)


def strength(ev):
    """급등 점수 = SCORE 특징 중 문턱 이상인 개수"""
    return sum(int(ev.get(z["f"]) is not None and ev[z["f"]] >= z["t"]) for z in SCORE)


def _load_score():
    global SCORE, PICK_K
    st = L.load("stats.json", {})
    if st.get("score", {}).get("feat"):
        SCORE, PICK_K = st["score"]["feat"], st["score"].get("k", PICK_K)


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
    """(매출 성장률, 분기말일, 그 분기 매출이 SEC에 처음 공시된 날) — 백테스트와 같은 기준"""
    import pandas as pd
    try:
        facts = json.loads(L.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"))
    except Exception as e:
        print("sec fail", cik, e)
        return None, None, None
    rq = L.quarterly_series(facts, L.REV_TAGS)
    kn = L.quarterly_known(facts, L.REV_TAGS)
    keys = sorted(rq)
    dt = pd.Timestamp(report_date)
    qe = [k for k in keys if k <= report_date and (dt - pd.Timestamp(k)).days <= 100]
    if not qe:
        return None, None, None
    cur = qe[-1]
    prev = [k for k in keys if 330 < (pd.Timestamp(cur) - pd.Timestamp(k)).days < 400]
    if not prev or not rq[prev[-1]] or rq[prev[-1]] <= 0:
        return None, cur, kn.get(cur)
    return round((rq[cur] / rq[prev[-1]] - 1) * 100, 1), cur, kn.get(cur)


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
                 "exit": L.add_trading_days(day, REB["hold"]),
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
    """규칙의 과거 성과 — 생존편향 보정·학습/검증 분리 (scripts/backtest.py).
    검증 기간에서 새 규칙이 전 규칙보다 나빠 'old'가 채택되면 실제 신호도 전 규칙(제외 3가지·손절 -15%)으로 바꿈"""
    global EXCL, HOLD, STOP, SCORE, PICK_K
    import backtest
    out = backtest.run()
    SCORE, PICK_K = out["score"]["feat"], out["score"]["k"]
    r = out["used"]  # 검증 결과로 채택된 규칙(새 규칙은 학습 기간에서 고름, 검증에서 나쁘면 전 규칙)
    EXCL, HOLD, STOP = dict(r["excl"]), r["hold"], r["stop"]
    out["holidays"] = L.nyse_holidays(date.today().isoformat(), (date.today() + timedelta(days=400)).isoformat())
    out.update({"rule": RULE, "excl": EXCL, "hold": HOLD, "stop": STOP})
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
        if L.CHANGED:  # 바뀐 게 없으면 시각도 그대로 → 커밋 없음
            L.save("updated.json", {"t": datetime.now(timezone.utc).isoformat(timespec="minutes")})
        print("changed", L.CHANGED)
        return

    raw = yf.download(list(ymap.values()) + ["^GSPC"], period="2y", auto_adjust=True, progress=False, threads=True)
    O, H, Lo, Cl, V = (raw[k] for k in ["Open", "High", "Low", "Close", "Volume"])
    spx = Cl["^GSPC"]
    dates = Cl.index
    today = date.today()

    try:  # 채택된 규칙(새/전)과 급등 점수를 먼저 정해 신호에 적용
        stats()
    except Exception as e:
        print("stats fail", e)
        _load_score()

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
            if prev and prev.get("rev") is not None and prev.get("rk"):
                ev["rev"], ev["q"], ev["rk"] = prev["rev"], prev.get("q"), prev["rk"]
            elif ev["r0"] >= RULE["r0"] and (ev["vr"] or 0) >= RULE["vr"] and meta[s].get("cik"):
                ev["rev"], ev["q"], ev["rk"] = revenue_growth(meta[s]["cik"], e["d"])
                time.sleep(0.12)
            else:
                ev["rev"], ev["q"], ev["rk"] = None, None, None
            # 매출이 아직 SEC에 안 나왔으면(실적 발표 직후 흔함) 다른 조건을 맞춘 종목만 '공시 대기'로 표시
            if ev["rev"] is None and not ev["rk"]:
                tmp = dict(ev, rev=RULE["rev"])
                if passes(tmp):
                    ev.update({"wait": True, "st": strength(dict(ev, rev=0)), "held": len(dates) - 1 - i0,
                               "px": round(float(c.dropna().iloc[-1]), 2), "news": prev.get("news") if prev else None,
                               "n": meta[s]["n"], "sec": meta[s]["s"], "i": meta[s]["i"]})
                    if ev["held"] <= 30:
                        sig.append(ev)
                continue
            if not passes(ev):
                continue
            # 진입 = 반응일과 '매출 공시일 다음 거래일' 중 늦은 날 종가 (백테스트와 같은 기준)
            ik = max(i0, int(dates.searchsorted(pd.Timestamp(ev["rk"]) + pd.Timedelta(days=1))))
            ev["st"] = strength(ev)
            if ik >= len(dates):  # 오늘 공시 → 다음 거래일 종가에 진입
                ev.update({"wait": True, "held": 0, "px": round(float(c.dropna().iloc[-1]), 2),
                           "news": prev.get("news") if prev else None,
                           "n": meta[s]["n"], "sec": meta[s]["s"], "i": meta[s]["i"]})
                sig.append(ev)
                continue
            ev["lag"] = ik - i0
            ev["din"] = dates[ik].strftime("%Y-%m-%d")
            ce = c.iloc[ik]
            ev["entry"] = round(float(ce), 2)
            ev["c0"] = round(float(c0), 2)
            # 추격 매수 경고(scripts/risk_backtest.py): 매출 공시를 기다리는 동안 반응일 종가보다 이미 많이 오른 진입
            ev["chase"] = round(float(ce / c0 - 1) * 100, 2)
            if ev["chase"] > CHASE_T:
                ev["warn"] = ["chase"]
            held = len(dates) - 1 - ik
            ev["held"] = held
            ev["px"] = round(float(c.dropna().iloc[-1]), 2)
            ev["ret"] = round(float(ev["px"] / ce - 1) * 100, 2)
            ev["spx"] = round(float(spx.iloc[-1] / spx.iloc[ik] - 1) * 100, 2)
            ev["exit20"] = L.add_trading_days(ev["din"], HOLD)  # NYSE 휴장일 반영
            ev["exit40"] = L.add_trading_days(ev["din"], 40)
            if held >= HOLD:
                ev["ret20"] = round(float(c.iloc[ik + HOLD] / ce - 1) * 100, 2)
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
    sig.sort(key=lambda x: (x["held"], -x.get("st", 0), -x["r0"]))
    upcoming.sort(key=lambda x: x["d"])
    L.save("signals.json", {"sig": sig, "asof": dates[-1].strftime("%Y-%m-%d")})
    L.save("upcoming.json", upcoming)
    if L.CHANGED:  # 바뀐 게 없으면 시각도 그대로 → 커밋 없음
        L.save("updated.json", {"t": datetime.now(timezone.utc).isoformat(timespec="minutes")})
    print("signals", len(sig), "upcoming", len(upcoming))


if __name__ == "__main__":
    main()
