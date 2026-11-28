"""미국 전체 보통주: 장기 이동평균선(60·120·200일)과 캔들 배치만으로 '1달 안 급등' 종목을 미리 찾는 규칙 연구

- 대상: 나스닥·NYSE·NYSE American 보통주 (그날 주가 $5 이상, 20일 평균 거래대금 $500만 이상인 날만 — 실제로 사고팔 수 있는 종목)
- 신호: 그날 종가 기준 조건 → 다음날 시가 매수
- 매도 방식: 20거래일 시간 청산 + (익절 +15/20/30%) × (손절 -7/-10/-15%) × (추적 손절: 최고 종가 대비 -10/-15%)
- 조건 조합(1~3개)을 2016~2021년 '거래당 평균 수익'으로 고르고 2022~2026년으로 검증
- 주 평균 2건 이상, 150주 이상에서 나온 규칙만 (특정 시기에 몰린 규칙 제외)
결과: research/surge_result.json
"""
import itertools
import json
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import lib as L  # noqa: E402
from universe import us_stocks  # noqa: E402

USE_VOL = os.environ.get("VOL") == "1"
OUT = os.path.join(os.path.dirname(__file__), "surge_vol_result.json" if USE_VOL else "surge_result.json")
HOLD = 20


def download(syms, start):
    import yfinance as yf
    frames = {k: [] for k in ("Open", "High", "Low", "Close", "Volume")}
    for i in range(0, len(syms), 250):
        chunk = [s.replace(".", "-") for s in syms[i:i + 250]]
        for t in range(3):
            try:
                raw = yf.download(chunk, start=start, auto_adjust=True, progress=False, threads=True)
                break
            except Exception as e:
                print("dl fail", i, e)
                time.sleep(10)
        for k in frames:
            frames[k].append(raw[k].astype("float32"))
        print("downloaded", i + len(chunk), flush=True)
    return {k: pd.concat(v, axis=1) for k, v in frames.items()}


def main():
    uni = us_stocks()
    syms = sorted(uni)
    print("universe", len(syms), flush=True)
    P = download(syms, "2015-01-01")
    C = P["Close"]
    keep = C.columns[C.notna().sum() > 300]
    O, H, Lo, C, V = (P[k][keep] for k in ("Open", "High", "Low", "Close", "Volume"))
    O, H, Lo, C, V = (x.values for x in (O, H, Lo, C, V))
    dates = P["Close"].index
    T, N = C.shape
    print("prices", C.shape, flush=True)

    def roll_mean(a, n):
        cs = np.nancumsum(np.nan_to_num(a), axis=0, dtype="float64")
        out = np.full(a.shape, np.nan, "float32")
        out[n - 1:] = ((cs[n - 1:] - np.vstack([np.zeros((1, a.shape[1])), cs[:-n]])) / n)
        cnt = pd.DataFrame(np.isnan(a)).rolling(n).sum().values
        out[cnt > 0] = np.nan
        return out

    def roll(a, n, fn):
        return getattr(pd.DataFrame(a).rolling(n), fn)().values.astype("float32")

    def sh(a, k):
        if k <= 0:
            return a
        pad = np.zeros((k, a.shape[1]), bool) if a.dtype == bool else np.full((k, a.shape[1]), np.nan, "float32")
        return np.vstack([pad, a[:-k]])
    ma = {n: roll_mean(C, n) for n in (60, 120, 200)}
    pc = sh(C, 1)
    body = np.abs(C - O)
    rng = H - Lo
    lower = np.minimum(C, O) - Lo
    upper = H - np.maximum(C, O)
    bull = C > O
    dv20 = roll_mean(C * V, 20)

    def recent(mask, k):  # 최근 k일 안에 한 번이라도
        return roll(mask.astype("float32"), k, "max") > 0

    def crossed_up(a, b, k):
        return recent((a > b) & (sh(a, 1) <= sh(b, 1)), k)

    spread = (np.maximum(np.maximum(ma[60], ma[120]), ma[200]) - np.minimum(np.minimum(ma[60], ma[120]), ma[200])) / C
    hh = lambda n: sh(roll(H, n, "max"), 1)
    below200_cnt = roll((C < ma[200]).astype("float32"), 120, "sum")
    cond = {
        # 장기 이동평균선
        "60일선 위": C > ma[60], "120일선 위": C > ma[120], "200일선 위": C > ma[200],
        "200일선 아래": C < ma[200],
        "장기 정배열(60>120>200)": (ma[60] > ma[120]) & (ma[120] > ma[200]),
        "장기 역배열(60<120<200)": (ma[60] < ma[120]) & (ma[120] < ma[200]),
        "60일선 상승": ma[60] > sh(ma[60], 10), "120일선 상승": ma[120] > sh(ma[120], 10),
        "200일선 상승": ma[200] > sh(ma[200], 20), "200일선 하락": ma[200] < sh(ma[200], 20),
        "200일선 상향 돌파(5일 내)": crossed_up(C, ma[200], 5),
        "60일선 상향 돌파(5일 내)": crossed_up(C, ma[60], 5),
        "60·120 골든크로스(10일 내)": crossed_up(ma[60], ma[120], 10),
        "60·200 골든크로스(10일 내)": crossed_up(ma[60], ma[200], 10),
        "장기선 밀집(3% 이내)": spread <= 0.03, "장기선 밀집(6% 이내)": spread <= 0.06,
        "200일선 바로 위(0~3%)": (C / ma[200] - 1 >= 0) & (C / ma[200] - 1 <= 0.03),
        "200일선 지지(저가 터치 후 위 마감)": (Lo <= ma[200]) & (C > ma[200]),
        "60일선 지지(저가 터치 후 위 마감)": (Lo <= ma[60]) & (C > ma[60]) & (ma[60] > sh(ma[60], 10)),
        "200일선보다 20%↑ 위": C / ma[200] >= 1.20, "200일선보다 30%↓ 아래": C / ma[200] <= 0.70,
        "오래 200일선 아래였다가 위로": (below200_cnt >= 100) & (C > ma[200]),
        # 캔들 배치
        "장대양봉(몸통 4%↑)": bull & (body / O >= 0.04),
        "상승 장악형": bull & (sh(C, 1) < sh(O, 1)) & (O <= sh(C, 1)) & (C >= sh(O, 1)),
        "망치형": (lower >= 2 * body) & (upper <= body) & (lower / C >= 0.02),
        "고가 부근 마감": (C - Lo) / np.where(rng > 0, rng, np.nan) >= 0.8,
        "갭 상승": O > sh(H, 1),
        "인사이드 바": (H < sh(H, 1)) & (Lo > sh(Lo, 1)),
        "NR7": rng <= roll(rng, 7, "min"),
        "3연속 양봉 상승": bull & sh(bull, 1) & sh(bull, 2) & (C > pc) & (pc > sh(C, 2)),
        "20일 고가 돌파": C > hh(20), "60일 고가 돌파": C > hh(60), "250일 고가 돌파": C > hh(250),
        "20일 박스권(폭 15%↓)": (roll(H, 20, "max") - roll(Lo, 20, "min")) / C <= 0.15,
        "10일 좁은 박스(폭 8%↓)": (roll(H, 10, "max") - roll(Lo, 10, "min")) / C <= 0.08,
        "저점 높이기(최근 10일 저점 > 앞 10일)": roll(Lo, 10, "min") > sh(roll(Lo, 10, "min"), 10),
        "52주 고가 5% 이내": C >= 0.95 * roll(H, 250, "max"),
        "20일 -25% 이상 하락": C / sh(C, 20) - 1 <= -0.25,
        "5일 연속 하락": (C < pc) & (sh(C, 1) < sh(C, 2)) & (sh(C, 2) < sh(C, 3)) & (sh(C, 3) < sh(C, 4)) & (sh(C, 4) < sh(C, 5)),
        "도지": body <= 0.1 * rng,
    }
    if USE_VOL:
        vr = V / sh(roll_mean(V, 20), 1)
        upv = roll(np.where(C > pc, V, 0).astype("float32"), 20, "sum")
        dnv = roll(np.where(C < pc, V, 0).astype("float32"), 20, "sum")
        cond.update({
            "거래량 2배↑": vr >= 2, "거래량 3배↑": vr >= 3, "거래량 5배↑": vr >= 5, "거래량 절반↓": vr <= 0.5,
            "20일 평균 거래량이 60일 평균의 1.5배↑": roll_mean(V, 20) / roll_mean(V, 60) >= 1.5,
            "최근 20일 상승일 거래량 > 하락일의 1.5배": upv >= 1.5 * dnv,
            "장대양봉 + 거래량 2배": bull & (body / O >= 0.04) & (vr >= 2),
            "60일 고가 돌파 + 거래량 2배": (C > hh(60)) & (vr >= 2),
            "200일선 돌파 + 거래량 2배": (C > ma[200]) & (pc <= sh(ma[200], 1)) & (vr >= 2),
        })
    names = list(cond)

    # 매도 방식별 거래 수익 (다음날 시가 매수)
    entry = np.vstack([O[1:], np.full((1, N), np.nan, "float32")])
    valid = np.zeros((T, N), bool)
    valid[:T - HOLD - 1] = True
    valid &= (dates.values[:, None] >= np.datetime64("2016-01-01"))
    valid &= ~np.isnan(ma[200]) & ~np.isnan(entry) & (C >= 5) & (dv20 >= 5e6)
    fut_ok = ~np.isnan(np.vstack([C[HOLD + 1:], np.full((HOLD + 1, N), np.nan, "float32")]))
    valid &= fut_ok
    rows = np.nonzero(valid.ravel())[0]
    print("samples", len(rows), flush=True)
    tday, tstk = rows // N, rows % N
    e = entry.ravel()[rows]

    def path(k):  # 매수 k일째(1=매수일) 고가·저가·종가
        idx = (tday + k) * N + tstk
        return H.ravel()[idx] / e - 1, Lo.ravel()[idx] / e - 1, C.ravel()[idx] / e - 1

    mx20 = np.full(len(e), -1.0, "float32")
    for k in range(1, HOLD + 1):
        mx20 = np.fmax(mx20, path(k)[0])

    def run(tp, sl, trail):
        out = np.full(len(e), np.nan, "float32")
        done = np.zeros(len(e), bool)
        peak = np.zeros(len(e), "float32")
        for k in range(HOLD):
            hi, lo, cl = path(k + 1)
            if sl is not None:
                hit = ~done & (lo <= sl)
                out[hit] = sl
                done |= hit
            if trail is not None and k > 0:
                lvl = (1 + peak) * (1 + trail) - 1
                hit = ~done & (lo <= lvl) & (lvl < 1)
                out[hit] = lvl[hit]
                done |= hit
            if tp is not None:
                hit = ~done & (hi >= tp)
                out[hit] = tp
                done |= hit
            peak = np.maximum(peak, np.nan_to_num(cl, nan=0))
        last = path(HOLD)[2]
        out[~done] = last[~done]
        return np.nan_to_num(out * 100, nan=0.0)

    exits = {}
    for tp in (None, 0.15, 0.20, 0.30):
        for sl in (None, -0.07, -0.10, -0.15):
            for trail in (None, -0.10, -0.15):
                nm = "20거래일 보유" + (f" · +{int(tp*100)}% 익절" if tp else "") + \
                     (f" · {int(sl*100)}% 손절" if sl else "") + (f" · 최고가 대비 {int(trail*100)}% 추적손절" if trail else "")
                exits[nm] = run(tp, sl, trail)
    print("exits", len(exits), flush=True)
    ref = exits["20거래일 보유 · +30% 익절 · -10% 손절"]

    B = {k: np.asarray(v).ravel()[rows] for k, v in cond.items()}
    del cond
    import gc
    gc.collect()
    years = pd.DatetimeIndex(dates.values[tday]).year.values
    iso = pd.DatetimeIndex(dates.values[tday]).isocalendar()
    weeks = (iso.year.values * 100 + iso.week.values)
    nweeks = len(np.unique(weeks))
    train = years <= 2021
    min_n = 2 * nweeks
    base = {"n": int(len(e)), "hit20": round(float((mx20 >= 0.2).mean()) * 100, 2),
            "hold20": round(float(exits["20거래일 보유"].mean()), 2), "ref": round(float(ref.mean()), 2)}
    print("base", base, flush=True)

    yi = (years - 2016).astype(int)
    NY = int(yi.max()) + 1

    def yearly(m, r):
        cnt = np.bincount(yi[m], minlength=NY)
        sm = np.bincount(yi[m], weights=r[m], minlength=NY)
        return cnt, np.where(cnt > 0, sm / np.maximum(cnt, 1), np.nan)

    def evalmask(m):
        """학습 점수 = 2016~2021 각 해 평균 수익의 평균 (한 해(2020 등)가 결과를 좌우하지 않게)"""
        n = int(m.sum())
        if n < min_n:
            return None
        cnt, ym = yearly(m, ref)
        if (cnt[:6] >= 10).sum() < 5 or cnt[6:].sum() < 150:
            return None
        return n, float(np.nanmean(ym[:6]))

    scored = {}
    for i, a in enumerate(names):
        r = evalmask(B[a])
        if r:
            scored[(i,)] = r
    for i, j in itertools.combinations(range(len(names)), 2):
        r = evalmask(B[names[i]] & B[names[j]])
        if r:
            scored[(i, j)] = r
    print("pairs", len(scored), flush=True)
    top_pairs = sorted([k for k in scored if len(k) == 2], key=lambda k: -scored[k][1])[:60]
    for pr in top_pairs:
        m0 = B[names[pr[0]]] & B[names[pr[1]]]
        for j in range(len(names)):
            if j in pr:
                continue
            key = tuple(sorted(pr + (j,)))
            if key in scored:
                continue
            r = evalmask(m0 & B[names[j]])
            if r:
                scored[key] = r
    print("triples", len(scored), flush=True)

    cand = sorted(scored, key=lambda k: -scored[k][1])[:200]
    results = []
    for key in cand:
        m = np.ones(len(e), bool)
        for j in key:
            m &= B[names[j]]
        wk = len(np.unique(weeks[m]))
        if wk < 150:
            continue
        mt, ms = m & train, m & ~train
        for en, r in exits.items():
            cnt, ym = yearly(m, r)
            tr_years = ym[:6]
            results.append({"conds": [names[j] for j in key], "exit": en, "n": int(m.sum()),
                            "per_week": round(m.sum() / nweeks, 2), "weeks": wk,
                            "hit20": round(float((mx20[m] >= 0.2).mean()) * 100, 1),
                            "tr_score": round(float(np.nanmean(tr_years)), 2),
                            "tr_minyear": round(float(np.nanmin(tr_years)), 2),
                            "tr_mean": round(float(r[mt].mean()), 2), "tr_win": round(float((r[mt] > 0).mean()) * 100),
                            "te_mean": round(float(r[ms].mean()), 2), "te_win": round(float((r[ms] > 0).mean()) * 100),
                            "te_score": round(float(np.nanmean(ym[6:])), 2),
                            "te_med": round(float(np.median(r[ms])), 2), "te_p10": round(float(np.percentile(r[ms], 10)), 1),
                            "te_p90": round(float(np.percentile(r[ms], 90)), 1),
                            "te_pf": round(float(r[ms][r[ms] > 0].sum() / max(1e-9, -r[ms][r[ms] < 0].sum())), 2),
                            "te_n": int(ms.sum()),
                            "years": {str(2016 + i): [int(cnt[i]), None if np.isnan(ym[i]) else round(float(ym[i]), 2)]
                                      for i in range(NY)}})
    df = pd.DataFrame(results).sort_values("tr_score", ascending=False)
    best = df.iloc[0]
    m = np.ones(len(e), bool)
    for c in best["conds"]:
        m &= B[c]
    r = exits[best["exit"]]
    by_year = {int(y): {"n": int((m & (years == y)).sum()), "mean": round(float(r[m & (years == y)].mean()), 2),
                        "win": round(float((r[m & (years == y)] > 0).mean()) * 100)} for y in np.unique(years)}
    single = [{"c": k, "n": int(B[k].sum()), "hit20": round(float((mx20[B[k]] >= 0.2).mean()) * 100, 2),
               "ref": round(float(ref[B[k]].mean()), 2)} for k in names]
    out = {"base": base, "weeks": nweeks, "universe": len(syms), "stocks": int(N),
           "best": df.head(300).to_dict("records"), "best_by_year": by_year,
           "single": sorted(single, key=lambda x: -x["ref"]),
           "by_exit_for_best_rule": df[df.conds.apply(tuple) == tuple(best["conds"])].to_dict("records")}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print("saved", flush=True)


if __name__ == "__main__":
    main()
