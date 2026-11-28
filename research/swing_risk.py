"""손절 줄이기 연구용 자료 (GitHub Actions에서 실행 — 샌드박스는 야후에 못 붙음)
스윙 기본 조건을 통과한 모든 신호의 진입 뒤 40거래일 가격 경로, S&P 500 지수 종가,
모든 실적 이벤트의 직전 60일 평균 거래대금(같은 업종 초대형주 판별용)을 저장.
결과: research/swing_risk_data.json.gz (분석은 오프라인 scripts/risk_backtest.py)
"""
import gzip
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import backtest as B  # noqa: E402

OUT = os.path.join(HERE, "swing_risk_data.json.gz")
H = 40


def main():
    import yfinance as yf
    d, _ = B.events()
    syms = sorted(d.s.unique())
    ymap = {s: s.replace(".", "-") for s in syms}
    raw = yf.download(list(ymap.values()) + ["^GSPC"], start="2015-06-01", auto_adjust=True,
                      progress=False, threads=True)
    O, Hh, L, C, V = (raw[k] for k in ["Open", "High", "Low", "Close", "Volume"])
    dates = C.index
    ds = [x.strftime("%Y-%m-%d") for x in dates]
    dv = (C * V).rolling(60).mean().shift(1) / 1e6  # 반응일 전날까지 60일 평균 거래대금(백만 달러)
    out = {"dates": ds, "spx": [None if v != v else round(float(v), 2) for v in C["^GSPC"].tolist()],
           "dv": {}, "paths": {}}
    for s, x, lag in zip(d.s, d.d, d.lag):
        y = ymap[s]
        i0 = int(dates.searchsorted(pd.Timestamp(x)))
        if y not in dv.columns or i0 >= len(dates):
            continue
        v = dv[y].iloc[i0]
        if v == v:
            out["dv"][f"{s}|{x}"] = round(float(v), 1)
    m = B.mask(d, B.NEW) & d.lag.notna()
    for s, x, lag in zip(d.s[m], d.d[m], d.lag[m]):
        y = ymap[s]
        if y not in C.columns:
            continue
        i0 = int(dates.searchsorted(pd.Timestamp(x)))
        ik = i0 + int(lag)
        if ik >= len(dates):
            continue
        ce = C[y].iloc[ik]
        c0 = C[y].iloc[i0]
        if not ce == ce:
            continue
        rows = []
        for k in range(0, H + 1):
            j = ik + k
            if j >= len(dates):
                break
            rows.append([None if not o == o else round(float(o / ce - 1) * 100, 2)
                         for o in (O[y].iloc[j], Hh[y].iloc[j], L[y].iloc[j], C[y].iloc[j])])
        out["paths"][f"{s}|{x}"] = {"ik": ds[ik], "chase": round(float(ce / c0 - 1) * 100, 2), "p": rows}
    with gzip.open(OUT, "wt", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    print("paths", len(out["paths"]), "dv", len(out["dv"]))


if __name__ == "__main__":
    main()
