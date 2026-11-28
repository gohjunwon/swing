"""미국 전체 보통주 — 장기 이동평균선·캔들 배치 검색기 (매일 장 마감 후)

규칙 (research/surge.py, 2016~2026 미국 보통주 520만 건 검증에서 두 기간 모두 플러스였던 규칙 중 최선):
  ① 주가가 200일선보다 30% 이상 아래 ② 60·120·200일선이 6% 안으로 모임 ③ 200일선 하락 중
  → 다음날 시가 매수, +30% 닿으면 익절, 아니면 20거래일 뒤 종가 매도
유동성: 주가 $5 이상, 20일 평균 거래대금 $500만 이상
결과: docs/data/surge.json
"""
import os
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research"))
import lib as L  # noqa: E402
from universe import us_stocks  # noqa: E402

TP, HOLD = 0.30, 20


def main():
    from surge import download
    uni = us_stocks()
    syms = sorted(uni)
    P = download(syms, (pd.Timestamp.today() - pd.Timedelta(days=500)).strftime("%Y-%m-%d"))
    O, H, Lo, C, V = (P[k] for k in ("Open", "High", "Low", "Close", "Volume"))
    dates = C.index
    ma = {n: C.rolling(n).mean() for n in (60, 120, 200)}
    spread = (pd.concat([ma[60], ma[120], ma[200]]).groupby(level=0).max() -
              pd.concat([ma[60], ma[120], ma[200]]).groupby(level=0).min()) / C
    dv20 = (C * V).rolling(20).mean()
    sig = (C / ma[200] <= 0.70) & (spread <= 0.06) & (ma[200] < ma[200].shift(20)) & (C >= 5) & (dv20 >= 5e6)
    old = {(h["s"], h["d"]): h for h in L.load("surge.json", {"hist": []}).get("hist", [])}
    hist = dict(old)
    for i in range(max(0, len(dates) - 45), len(dates)):
        day = dates[i].strftime("%Y-%m-%d")
        row = sig.iloc[i]
        for y in row.index[row.fillna(False).values]:
            s = y.replace("-", ".") if y.replace("-", ".") in uni else y
            c = C[y]
            e = {"s": s, "n": uni.get(s, {}).get("n", s), "x": uni.get(s, {}).get("x", ""), "d": day,
                 "close": round(float(c.iloc[i]), 2),
                 "d200": round(float(c.iloc[i] / ma[200][y].iloc[i] - 1) * 100, 1),
                 "spread": round(float(spread[y].iloc[i]) * 100, 1),
                 "dv": round(float(dv20[y].iloc[i]) / 1e6, 1)}
            if i + 1 < len(dates) and not np.isnan(O[y].iloc[i + 1]):
                ent = float(O[y].iloc[i + 1])
                e["entry"] = round(ent, 2)
                e["entry_d"] = dates[i + 1].strftime("%Y-%m-%d")
                e["tp"] = round(ent * (1 + TP), 2)
                hi = H[y].iloc[i + 1:i + 1 + HOLD]
                hit = hi[hi >= ent * (1 + TP)]
                held = min(HOLD, len(dates) - 1 - i)
                e["held"] = held
                if len(hit):
                    e["result"], e["exit_d"], e["why"] = 30.0, hit.index[0].strftime("%Y-%m-%d"), "익절"
                elif held >= HOLD:
                    j = i + HOLD
                    e["result"] = round(float(c.iloc[j] / ent - 1) * 100, 2)
                    e["exit_d"], e["why"] = dates[j].strftime("%Y-%m-%d"), "20일 경과"
                last = c.dropna().iloc[-1]
                e["now"] = round(float(last), 2)
                e["ret"] = round(float(last / ent - 1) * 100, 2)
            e["exit_plan"] = (dates[i] + pd.tseries.offsets.BDay(HOLD + 1)).strftime("%Y-%m-%d")
            hist[(s, day)] = e
    # 같은 종목이 며칠 연속 조건을 맞추면 첫 신호만 (보유 기간 20거래일 안의 반복 신호 제외)
    kept, last = [], {}
    for h in sorted(hist.values(), key=lambda x: (x["d"], x["s"])):
        p = last.get(h["s"])
        if p and len(pd.bdate_range(p, h["d"])) - 1 <= HOLD:
            continue
        last[h["s"]] = h["d"]
        kept.append(h)
    hl = sorted(kept, key=lambda x: (x["d"], x["s"]), reverse=True)[:400]
    L.save("surge.json", {"hist": hl, "asof": dates[-1].strftime("%Y-%m-%d"),
                          "t": datetime.now(timezone.utc).isoformat(timespec="minutes"), "universe": len(syms)})
    print("surge signals today", sum(1 for h in hl if h["d"] == dates[-1].strftime("%Y-%m-%d")))


if __name__ == "__main__":
    main()
