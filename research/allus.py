"""미국 전체 종목: 장기 이동평균선(60·120·200일)과 캔들 배치만으로 1달 안 급등 종목 찾기 (GitHub Actions)

대상: 나스닥·NYSE·NYSE American 보통주 (ETF·우선주·워런트 제외)
매매 가능 조건(신호가 아닌 위험 관리): 주가 5달러 이상, 최근 20일 평균 거래대금 200만 달러 이상
진입: 신호 다음날 시가. 매도 규칙 여러 개(20일 보유, 손절·익절, 추적 손절)를 함께 비교
2016~2021년으로 고르고 2022~2026년으로 검증
결과: research/allus_result.json
"""
import io
import itertools
import json
import os
import sys
import time
import urllib.request

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import lib as L  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "allus_result.json")
H = 20  # 1달 = 20거래일


def us_symbols():
    out = []
    for url, sym_col, etf_col in (("https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt", "Symbol", "ETF"),
                                  ("https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt", "ACT Symbol", "ETF")):
        txt = L.get(url).decode("utf-8", "ignore")
        df = pd.read_csv(io.StringIO(txt), sep="|")
        df = df[df[sym_col].notna() & (df["Test Issue"] == "N") & (df[etf_col] == "N")]
        name_col = "Security Name"
        for s, n in zip(df[sym_col], df[name_col]):
            s = str(s)
            n = str(n).lower()
            if any(ch in s for ch in "$.^=") or len(s) > 5:
                continue
            if any(w in n for w in ("warrant", "right", "unit", "preferred", "depositary", "notes", "% ", "fund", "trust")):
                continue
            out.append(s)
    return sorted(set(out))


def download(syms, start):
    import yfinance as yf
    frames = []
    for i in range(0, len(syms), 250):
        chunk = syms[i:i + 250]
        for t in range(3):
            try:
                df = yf.download(chunk, start=start, auto_adjust=True, progress=False, threads=True)
                break
            except Exception as e:
                print("dl fail", i, e)
                time.sleep(10)
        else:
            continue
        frames.append(df[["Open", "High", "Low", "Close", "Volume"]].astype("float32"))
        print("downloaded", i + len(chunk), flush=True)
    return pd.concat(frames, axis=1)


def features(o, h, l, c, v):
    """한 종목의 조건 배열(dict[name] -> bool array)"""
    s = lambda x: pd.Series(x)
    C = s(c); O = s(o); Hh = s(h); Lw = s(l)
    ma = {n: C.rolling(n).mean() for n in (20, 60, 120, 200)}
    pc = C.shift(1)
    body = (C - O).abs()
    rng = Hh - Lw
    up = C > O
    dn = C < O
    lower = np.minimum(C, O) - Lw
    upper = Hh - np.maximum(C, O)
    slope = lambda m, k: m > m.shift(k)
    cross = lambda a, b, k: ((a > b) & (a.shift(1) <= b.shift(1))).rolling(k).max().fillna(0).astype(bool)
    spread3 = (pd.concat([ma[60], ma[120], ma[200]], axis=1).max(axis=1) -
               pd.concat([ma[60], ma[120], ma[200]], axis=1).min(axis=1)) / C
    hi20 = Hh.rolling(20).max().shift(1)
    lo20 = Lw.rolling(20).min().shift(1)
    hi252 = Hh.rolling(252).max().shift(1)
    f = {
        # 장기 이동평균선
        "60일선 위": C > ma[60], "120일선 위": C > ma[120], "200일선 위": C > ma[200],
        "200일선 아래": C < ma[200],
        "정배열(60>120>200)": (ma[60] > ma[120]) & (ma[120] > ma[200]),
        "역배열(60<120<200)": (ma[60] < ma[120]) & (ma[120] < ma[200]),
        "60일선 상승": slope(ma[60], 5), "120일선 상승": slope(ma[120], 10), "200일선 상승": slope(ma[200], 20),
        "200일선 하락": ~slope(ma[200], 20),
        "200일선 상승 전환(10일 내)": slope(ma[200], 5) & ~slope(ma[200].shift(10), 5),
        "60일선 돌파(3일 내)": cross(C, ma[60], 3), "120일선 돌파(3일 내)": cross(C, ma[120], 3),
        "200일선 돌파(3일 내)": cross(C, ma[200], 3),
        "60·120 골든크로스(10일 내)": cross(ma[60], ma[120], 10),
        "120·200 골든크로스(20일 내)": cross(ma[120], ma[200], 20),
        "장기이평 밀집(3% 이내)": spread3 <= 0.03, "장기이평 밀집(6% 이내)": spread3 <= 0.06,
        "200일선 근처(±3%)": (C / ma[200] - 1).abs() <= 0.03,
        "200일선 20%↑ 위": C / ma[200] >= 1.2, "200일선 20%↓ 아래": C / ma[200] <= 0.8,
        "60일선 15%↓ 아래": C / ma[60] <= 0.85,
        "60일선 눌림(정배열 중 터치)": (Lw <= ma[60]) & (C > ma[60]) & (ma[60] > ma[120]),
        "120일선 눌림": (Lw <= ma[120]) & (C > ma[120]) & slope(ma[120], 10),
        "200일선 눌림": (Lw <= ma[200]) & (C > ma[200]) & slope(ma[200], 20),
        # 캔들 배치
        "장대양봉(몸통 4%↑)": up & (body / O >= 0.04), "장대음봉(몸통 4%↑)": dn & (body / O >= 0.04),
        "망치형": (lower >= 2 * body) & (upper <= body) & (lower / C >= 0.02),
        "상승 장악형": up & (C.shift(1) < O.shift(1)) & (O <= C.shift(1)) & (C >= O.shift(1)),
        "인사이드 바": (Hh < Hh.shift(1)) & (Lw > Lw.shift(1)),
        "NR7": rng <= rng.rolling(7).min(),
        "고가 마감": (C - Lw) / rng >= 0.85,
        "3일 연속 양봉": up & up.shift(1) & up.shift(2),
        "3일 연속 하락": (C < pc) & (pc < C.shift(2)) & (C.shift(2) < C.shift(3)),
        "갭 상승": O > Hh.shift(1), "긴 위꼬리": (upper >= 2 * body) & (upper / C >= 0.02),
        "20일 박스 돌파": C > hi20, "20일 박스 이탈": C < lo20,
        "20일 좁은 박스(범위 10%↓)": (hi20 / lo20 - 1) <= 0.10,
        "52주 신고가 돌파": C > hi252,
        "20일 +20%↑": C / C.shift(20) >= 1.2, "20일 -20%↓": C / C.shift(20) <= 0.8,
    }
    return {k: np.nan_to_num(np.asarray(v, dtype=float), nan=0).astype(bool) for k, v in f.items()}


def exits(o, h, l, c):
    """다음날 시가 진입 후 매도 규칙별 수익률(%)"""
    n = len(c)
    out = {}
    e = np.roll(o, -1)
    idx = np.arange(n)
    hs = np.stack([np.roll(h, -k) for k in range(1, H + 1)])  # k일째 고가 (1=진입일)
    ls = np.stack([np.roll(l, -k) for k in range(1, H + 1)])
    cs = np.stack([np.roll(c, -k) for k in range(1, H + 1)])
    os_ = np.stack([np.roll(o, -k) for k in range(1, H + 1)])
    ok = idx < n - H - 1
    rules = {"20일 보유": (None, None, None)}
    for sl in (0.07, 0.10, 0.15):
        rules[f"손절 -{int(sl*100)}% · 20일 보유"] = (sl, None, None)
        for tp in (0.20, 0.30, 0.50):
            rules[f"손절 -{int(sl*100)}% · 익절 +{int(tp*100)}%"] = (sl, tp, None)
    for tr in (0.10, 0.15, 0.20):
        rules[f"고점 대비 -{int(tr*100)}% 추적 손절"] = (None, None, tr)
        rules[f"손절 -10% · 고점 대비 -{int(tr*100)}% 추적"] = (0.10, None, tr)
    for name, (sl, tp, tr) in rules.items():
        res = cs[H - 1] / e - 1
        done = np.zeros(n, bool)
        peak = e.copy()
        for k in range(H):
            hi, lo = hs[k], ls[k]
            op = os_[k] if k > 0 else e  # 진입일은 시가에 샀으므로 갭 없음
            if sl is not None:
                lvl = e * (1 - sl)
                hit = ~done & (lo <= lvl)
                res[hit] = np.minimum(lvl, op)[hit] / e[hit] - 1  # 시가가 이미 손절가 아래면 시가에 매도
                done |= hit
            if tr is not None:
                lvl = peak * (1 - tr)
                hit = ~done & (lo <= lvl) & (k > 0)
                res[hit] = np.minimum(lvl, op)[hit] / e[hit] - 1
                done |= hit
            if tp is not None:
                lvl = e * (1 + tp)
                hit = ~done & (hi >= lvl)
                res[hit] = np.maximum(lvl, op)[hit] / e[hit] - 1  # 시가가 목표가 위면 시가에 매도
                done |= hit
            peak = np.maximum(peak, hi)
        out[name] = np.where(ok, res * 100, np.nan).astype("float32")
    mx = (hs.max(axis=0) / e - 1) * 100
    out["_max"] = np.where(ok, mx, np.nan).astype("float32")
    return out


def main():
    syms = us_symbols()
    print("symbols", len(syms), flush=True)
    raw = download(syms, "2015-01-01")
    dates = raw.index
    years = dates.year.values
    iso = dates.isocalendar()
    wk_all = (iso.year.values * 100 + iso.week.values)
    conds, rets, yrs, wks = {}, {}, [], []
    used = 0
    for s in syms:
        try:
            o, h, l, c, v = (raw[k][s].values for k in ["Open", "High", "Low", "Close", "Volume"])
        except KeyError:
            continue
        if np.isnan(c).all():
            continue
        dv = pd.Series(c * v).rolling(20).mean().values
        valid = (~np.isnan(c)) & (c >= 5) & (dv >= 2e6) & (dates >= "2016-01-01")
        valid &= ~np.isnan(pd.Series(c).rolling(200).mean().values)
        valid &= ~np.isnan(np.roll(c, -(H + 1))) & (np.arange(len(c)) < len(c) - H - 1)
        if valid.sum() < 50:
            continue
        used += 1
        f = features(o, h, l, c, v)
        x = exits(np.nan_to_num(o), np.nan_to_num(h), np.nan_to_num(l), np.nan_to_num(c))
        for k, a in f.items():
            conds.setdefault(k, []).append(np.packbits(a[valid]) if False else a[valid])
        for k, a in x.items():
            rets.setdefault(k, []).append(a[valid])
        yrs.append(years[valid])
        wks.append(wk_all[valid])
    print("stocks used", used, flush=True)
    names = list(conds)
    B = np.stack([np.concatenate(conds[k]) for k in names])
    del conds
    R = {k: np.nan_to_num(np.concatenate(v), nan=0.0) for k, v in rets.items()}
    del rets
    yrs = np.concatenate(yrs)
    wks = np.concatenate(wks)
    nweeks = len(np.unique(wks))
    train = yrs <= 2021
    N = len(yrs)
    print("samples", N, flush=True)
    base = {k: round(float(v.mean()), 2) for k, v in R.items()}
    surge = R["_max"] >= 20
    base_surge = round(float(surge.mean()) * 100, 2)
    exit_names = [k for k in R if k != "_max"]

    def evaluate(mask):
        n = int(mask.sum())
        if n < 2 * nweeks:  # 주 평균 2건 이상
            return None
        mt, ms = mask & train, mask & ~train
        if mt.sum() < 300 or ms.sum() < 150:
            return None
        wk = len(np.unique(wks[mask]))
        if wk < 150:
            return None
        rec = {"n": n, "per_week": round(n / nweeks, 1), "weeks": wk,
               "surge": round(float(surge[mask].mean()) * 100, 1),
               "surge_te": round(float(surge[ms].mean()) * 100, 1), "ex": {}}
        it, is_ = np.flatnonzero(mt), np.flatnonzero(ms)
        for en in exit_names:
            a, b = R[en][it], R[en][is_]
            rec["ex"][en] = [round(float(a.mean()), 2), round(float((a > 0).mean()) * 100),
                             round(float(b.mean()), 2), round(float((b > 0).mean()) * 100),
                             round(float(np.percentile(b, 10)), 1)]
        return rec

    results = []
    single = {}
    for i, k in enumerate(names):
        rec = evaluate(B[i])
        if rec:
            rec["conds"] = [k]
            results.append(rec)
            single[k] = max(v[0] for v in rec["ex"].values())
    print("singles", len(results), flush=True)
    for i, j in itertools.combinations(range(len(names)), 2):
        rec = evaluate(B[i] & B[j])
        if rec:
            rec["conds"] = [names[i], names[j]]
            results.append(rec)
    print("pairs", len(results), flush=True)
    topk = [names.index(k) for k, _ in sorted(single.items(), key=lambda x: -x[1])[:22]]
    for a, b, c3 in itertools.combinations(topk, 3):
        rec = evaluate(B[a] & B[b] & B[c3])
        if rec:
            rec["conds"] = [names[a], names[b], names[c3]]
            results.append(rec)
    print("triples", len(results), flush=True)
    for rec in results:  # 학습 기간 최고 매도 규칙 (선택은 학습 기간 기준)
        best = max(rec["ex"].items(), key=lambda kv: kv[1][0])
        rec["best_exit"], rec["best"] = best[0], best[1]
    results.sort(key=lambda r: -r["best"][0])
    top = results[:150]
    # 두 기간 모두 좋은 (규칙, 매도) 쌍 — 참고용
    pairs = []
    for rec in results:
        for en, v in rec["ex"].items():
            pairs.append({"conds": rec["conds"], "exit": en, "v": v, "per_week": rec["per_week"], "weeks": rec["weeks"],
                          "surge_te": rec["surge_te"], "min": min(v[0], v[2])})
    pairs.sort(key=lambda x: -x["min"])
    robust = pairs[:200]
    # 최상위 규칙의 연도별 성과
    yearly = []
    for rec in robust[:10]:
        m = np.ones(N, bool)
        for k in rec["conds"]:
            m &= B[names.index(k)]
        r = R[rec["exit"]]
        yearly.append({str(y): [int((m & (yrs == y)).sum()), round(float(r[m & (yrs == y)].mean()), 2)]
                       for y in np.unique(yrs) if (m & (yrs == y)).sum()})
    out = {"stocks": used, "samples": N, "weeks": nweeks, "base": base, "base_surge": base_surge,
           "top": top, "robust": robust, "yearly_robust10": yearly, "exits": exit_names}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
    print("saved", flush=True)


if __name__ == "__main__":
    main()
