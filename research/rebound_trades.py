"""급락 반등 규칙(S&P 500)의 개별 거래 목록 (2021-06 이후) → research/rebound_trades.json"""
import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import lib as L  # noqa: E402


def main():
    import yfinance as yf
    meta = L.constituents()
    ymap = {s: s.replace(".", "-") for s in meta}
    raw = yf.download(list(ymap.values()) + ["^GSPC"], start="2021-01-01", auto_adjust=True, progress=False, threads=True)
    H, Lo, C = raw["High"], raw["Low"], raw["Close"]
    spx = C["^GSPC"]
    pc = C.shift(1)
    tr = pd.concat([H - Lo, (H - pc).abs(), (Lo - pc).abs()]).groupby(level=0).max()
    atrp = tr.rolling(20).mean() / C
    down = C < pc
    sig = (C / C.shift(20) - 1 <= -0.30) & (C / C.shift(5) - 1 <= -0.10) & down & down.shift(1) & down.shift(2) & (atrp >= 0.06)
    out = []
    dates = C.index
    for y in ymap.values():
        if y not in C.columns:
            continue
        for i in range(len(dates) - 5):
            if bool(sig[y].iloc[i]) and C[y].iloc[i] == C[y].iloc[i] and C[y].iloc[i + 5] == C[y].iloc[i + 5]:
                out.append({"s": y, "d": dates[i].strftime("%Y-%m-%d"), "x": dates[i + 5].strftime("%Y-%m-%d"),
                            "r": round(float(C[y].iloc[i + 5] / C[y].iloc[i] - 1) * 100, 2)})
    spxs = {d.strftime("%Y-%m-%d"): round(float(v), 2) for d, v in spx.dropna().items()}
    with open(os.path.join(os.path.dirname(__file__), "rebound_trades.json"), "w") as f:
        json.dump({"trades": out, "spx": spxs}, f)
    print("trades", len(out))


if __name__ == "__main__":
    main()
