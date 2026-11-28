"""급락 반등 전략 최적화 (GitHub Actions)

1주 +10% 상승 종목의 공통점(폭락·고변동성·이동평균선 아래·연속 하락·장대음봉 등)을 조합하고,
진입(신호일 종가 / 다음날 시가)과 매도(5·10거래일 보유, +10%·+15% 익절, -10%·-15% 손절)를 함께 바꿔 가며
2016~2021년에서 '거래당 평균 수익'이 가장 큰 규칙을 고르고 2022~2026년으로 검증한다.
조건: 주 평균 1건 이상, 100주 이상에서 발생(특정 폭락기에만 몰린 규칙 제외)
결과: research/rebound_result.json
"""
import itertools
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.dirname(__file__))
import lib as L  # noqa: E402

US = os.environ.get("UNIVERSE") == "us"
OUT = os.path.join(os.path.dirname(__file__), "rebound_us_result.json" if US else "rebound_result.json")


def main():
    import yfinance as yf
    if US:
        from universe import us_stocks
        from surge import download
        syms = sorted(us_stocks())
        P = download(syms + ["^GSPC"], "2015-01-01")
        spx = P["Close"]["^GSPC"].astype("float64")
        keep = [c for c in P["Close"].columns if c != "^GSPC" and P["Close"][c].notna().sum() > 300]
        O, H, Lo, C, Vv = (P[k][keep].astype("float32") for k in ["Open", "High", "Low", "Close", "Volume"])
        liq = ((C >= 5) & ((C * Vv).rolling(20).mean() >= 5e6)).values
    else:
        meta = L.constituents()
        syms = list(meta)
        ymap = {s: s.replace(".", "-") for s in syms}
        raw = yf.download(list(ymap.values()) + ["^GSPC"], start="2015-01-01", auto_adjust=True,
                          progress=False, threads=True)
        O, H, Lo, C = (raw[k].astype("float64") for k in ["Open", "High", "Low", "Close"])
        spx = C["^GSPC"]
        cols = [ymap[s] for s in syms if ymap[s] in C.columns]
        O, H, Lo, C = (x[cols] for x in (O, H, Lo, C))
        liq = np.ones(C.shape, bool)
    pc = C.shift(1)
    ma = {n: C.rolling(n).mean() for n in (5, 20, 60, 200)}
    body = (C - O).abs()
    lower = np.minimum(C, O) - Lo
    tr = pd.concat([H - Lo, (H - pc).abs(), (Lo - pc).abs()]).groupby(level=0).max()
    atrp = tr.rolling(20).mean() / C
    d = C.diff()
    rsi = 100 - 100 / (1 + d.clip(lower=0).rolling(14).mean() / (-d.clip(upper=0)).rolling(14).mean())
    down = C < pc
    r20 = C / C.shift(20) - 1
    r5 = C / C.shift(5) - 1
    m20 = spx / spx.shift(20) - 1
    mk200 = spx > spx.rolling(200).mean()

    valid = (C.index >= "2016-01-01") & (np.arange(len(C)) < len(C) - 11)
    rows = (ma[200].notna().values & C.notna().values & C.shift(-10).notna().values & O.shift(-1).notna().values
            & valid[:, None] & liq)
    days = np.repeat(np.arange(len(C))[:, None], C.shape[1], axis=1)[rows]
    stk = np.repeat(np.arange(C.shape[1])[None, :], len(C), axis=0)[rows]
    years = C.index.year.values[days]
    iso = C.index.isocalendar()
    weeks = (iso.year.values * 100 + iso.week.values)[days]
    nweeks = len(np.unique(weeks))
    Cv, Ov, Hv, Lv = C.values, O.values, H.values, Lo.values
    print("samples", rows.sum())

    # 진입·매도 방식별 거래 수익(%) 미리 계산
    def trade(entry_next_open, hold, tp, sl):
        e = Ov[days + 1, stk] if entry_next_open else Cv[days, stk]
        start = 1 if not entry_next_open else 1  # 진입 다음 봉부터 익절·손절 확인 (다음날 시가 진입이면 그날 장중 포함)
        ret = Cv[days + hold, stk] / e - 1
        done = np.zeros(len(e), bool)
        out = ret.copy()
        for k in range(start, hold + 1):
            hi = Hv[days + k, stk] / e - 1
            lo = Lv[days + k, stk] / e - 1
            if sl is not None:  # 같은 날 둘 다 닿으면 손절로 (보수적)
                hit = ~done & (lo <= sl)
                out[hit] = sl
                done |= hit
            if tp is not None:
                hit = ~done & (hi >= tp)
                out[hit] = tp
                done |= hit
        return np.nan_to_num(out * 100, nan=0.0)

    exits = {}
    for eo in (False, True):
        for hold in (5, 10):
            for tp in (None, 0.10, 0.15):
                for sl in (None, -0.10, -0.15):
                    name = f'{"다음날 시가" if eo else "신호일 종가"} 매수 · {hold}일 보유' + \
                        (f" · +{int(tp*100)}% 익절" if tp else "") + (f" · {int(sl*100)}% 손절" if sl else "")
                    exits[name] = trade(eo, hold, tp, sl)
    print("exits", len(exits))

    def f(x):
        a = x.values if hasattr(x, "values") else np.asarray(x)
        return a[rows]

    mkb = lambda s: np.repeat(s.values[:, None], C.shape[1], axis=1)
    opts = {
        "20일 하락": {"-20%↓": f(r20 <= -0.20), "-25%↓": f(r20 <= -0.25), "-30%↓": f(r20 <= -0.30), "-40%↓": f(r20 <= -0.40)},
        "5일 하락": {"-": None, "-10%↓": f(r5 <= -0.10), "-15%↓": f(r5 <= -0.15)},
        "연속 하락": {"-": None, "3일 연속": f(down & down.shift(1) & down.shift(2))},
        "이동평균 이격": {"-": None, "60일선 -20%↓": f(C / ma[60] <= 0.80), "200일선 -30%↓": f(C / ma[200] <= 0.70),
                    "20일선 -15%↓": f(C / ma[20] <= 0.85)},
        "변동성": {"-": None, "ATR 4%↑": f(atrp >= 0.04), "ATR 6%↑": f(atrp >= 0.06)},
        "오늘 캔들": {"-": None, "음봉": f(C < O), "장대음봉": f((C < O) & (body / O >= 0.03)),
                  "아래꼬리(망치)": f(lower >= 1.5 * body), "양봉 반등": f((C > O) & (C > pc))},
        "RSI": {"-": None, "30↓": f(rsi <= 30), "20↓": f(rsi <= 20)},
        "시장": {"-": None, "시장 상승 추세(200일선 위)": f(mkb(mk200)), "시장 20일 -10%↓": f(mkb(m20 <= -0.10)),
               "시장 20일 -10% 아님": f(mkb(m20 > -0.10))},
    }
    keys = list(opts)
    train = years <= 2021
    res = []
    for combo in itertools.product(*[list(opts[k].items()) for k in keys]):
        m = np.ones(rows.sum(), bool)
        for _, v in combo:
            if v is not None:
                m &= v
        n = int(m.sum())
        if n < nweeks:  # 주 평균 1건 이상
            continue
        wk = len(np.unique(weeks[m]))
        if wk < 100:
            continue
        mt, ms = m & train, m & ~train
        if mt.sum() < 200 or ms.sum() < 100:
            continue
        for en, r in exits.items():
            res.append({"rule": {k: c[0] for k, c in zip(keys, combo) if c[1] is not None}, "exit": en,
                        "n": n, "per_week": round(n / nweeks, 2), "weeks": wk,
                        "tr_mean": round(float(r[mt].mean()), 2), "tr_win": round(float((r[mt] > 0).mean()) * 100),
                        "te_mean": round(float(r[ms].mean()), 2), "te_win": round(float((r[ms] > 0).mean()) * 100),
                        "te_med": round(float(np.median(r[ms])), 2), "te_n": int(ms.sum()),
                        "te_p10": round(float(np.percentile(r[ms], 10)), 1)})
    print("rules", len(res))
    df = pd.DataFrame(res)
    best = df.sort_values("tr_mean", ascending=False).head(300)
    # 기준선: 아무 종목이나 같은 방식으로 샀을 때
    base = {en: round(float(r.mean()), 2) for en, r in exits.items()}
    # 최종 후보: 학습 기간 상위 1개의 연도별 성과
    top = best.iloc[0]
    m = np.ones(rows.sum(), bool)
    for k, c in top["rule"].items():
        m &= opts[k][c]
    r = exits[top["exit"]]
    by_year = {int(y): {"n": int((m & (years == y)).sum()), "mean": round(float(r[m & (years == y)].mean()), 2),
                        "win": round(float((r[m & (years == y)] > 0).mean()) * 100)}
               for y in np.unique(years) if (m & (years == y)).sum()}
    out = {"samples": int(rows.sum()), "weeks": nweeks, "base": base, "best": best.to_dict("records"),
           "top_by_year": by_year,
           "best_by_test_only_for_reference": df.sort_values("te_mean", ascending=False).head(20).to_dict("records")}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
    print("saved")


if __name__ == "__main__":
    main()
