"""1주(5거래일) 안에 +10% 오른 S&P 500 종목의 상승 직전 공통점 탐색 (GitHub Actions)

- 매 거래일·종목마다 그날 종가 기준 캔들 배치·이동평균 관계·추세·변동성 조건 약 70개를 계산
- 결과: 5거래일 뒤 종가가 +10% 이상이면 '상승' (참고로 5일 안 고가 +10% 터치도 계산)
- 조건 1~3개 조합마다 '그 조건이 나왔을 때 상승할 확률'을 구하고,
  주 평균 2건 이상 나오는 조합만 남겨 2016~2021 / 2022~2026 두 기간에서 따로 확인
결과: research/weekly10_result.json
"""
import itertools
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import lib as L  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "weekly10_result.json")


def main():
    import yfinance as yf
    meta = L.constituents()
    syms = list(meta)
    ymap = {s: s.replace(".", "-") for s in syms}
    raw = yf.download(list(ymap.values()) + ["^GSPC"], start="2015-01-01", auto_adjust=True,
                      progress=False, threads=True)
    O, H, Lo, C, V = (raw[k].astype("float32") for k in ["Open", "High", "Low", "Close", "Volume"])
    spx = C["^GSPC"]
    cols = [ymap[s] for s in syms if ymap[s] in C.columns]
    O, H, Lo, C, V = (x[cols] for x in (O, H, Lo, C, V))
    print("prices", C.shape)

    ma = {n: C.rolling(n).mean() for n in (5, 20, 60, 120, 200)}
    pc = C.shift(1)
    rng = (H - Lo)
    body = (C - O).abs()
    upper = H - np.maximum(C, O)
    lower = np.minimum(C, O) - Lo
    ret1 = C / pc - 1
    tr = pd.concat([rng, (H - pc).abs(), (Lo - pc).abs()]).groupby(level=0).max()
    atr = tr.rolling(20).mean()
    delta = C.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rsi = 100 - 100 / (1 + gain / loss)
    bbw = (C.rolling(20).std() * 4) / ma[20]
    volr = V / V.rolling(20).mean().shift(1)
    spread = (pd.concat([ma[5], ma[20], ma[60]]).groupby(level=0).max() -
              pd.concat([ma[5], ma[20], ma[60]]).groupby(level=0).min()) / C
    down = (C < pc)
    cross = lambda a, b, k: ((a > b) & (a.shift(1) <= b.shift(1))).rolling(k).max().astype(bool)
    spx_ma200 = spx.rolling(200).mean()

    def mk(df_bool):
        return df_bool.fillna(False).astype(bool)

    cond = {
        # 캔들 (오늘 = 상승 직전 마지막 일봉)
        "오늘 양봉": C > O, "오늘 음봉": C < O,
        "오늘 장대양봉(몸통 3%↑)": (C > O) & (body / O >= 0.03),
        "오늘 장대음봉(몸통 3%↑)": (C < O) & (body / O >= 0.03),
        "망치형(아래꼬리 길게)": (lower >= 2 * body) & (lower / C >= 0.02) & (upper <= body),
        "역망치형(위꼬리 길게)": (upper >= 2 * body) & (upper / C >= 0.02) & (lower <= body),
        "도지": body <= 0.1 * rng,
        "고가 부근 마감": (C - Lo) / rng >= 0.8, "저가 부근 마감": (C - Lo) / rng <= 0.2,
        "갭 하락 출발": O < Lo.shift(1), "갭 상승 출발": O > H.shift(1),
        "3일 연속 하락": down & down.shift(1) & down.shift(2),
        "5일 연속 하락": down & down.shift(1) & down.shift(2) & down.shift(3) & down.shift(4),
        "상승 장악형": (C > O) & (C.shift(1) < O.shift(1)) & (O <= C.shift(1)) & (C >= O.shift(1)),
        "하락 장악형": (C < O) & (C.shift(1) > O.shift(1)) & (O >= C.shift(1)) & (C <= O.shift(1)),
        "인사이드 바": (H < H.shift(1)) & (Lo > Lo.shift(1)),
        "NR7(7일 중 가장 좁은 범위)": rng <= rng.rolling(7).min(),
        "넓은 범위(ATR 1.5배↑)": rng >= 1.5 * atr,
        "오늘 -5% 이하 급락": ret1 <= -0.05, "오늘 +5% 이상 급등": ret1 >= 0.05,
        "어제 장대음봉+오늘 양봉": (C.shift(1) < O.shift(1)) & (body.shift(1) / O.shift(1) >= 0.03) & (C > O),
        # 이동평균선
        **{f"{n}일선 위": C > ma[n] for n in (5, 20, 60, 120, 200)},
        **{f"{n}일선 아래": C < ma[n] for n in (5, 20, 60, 120, 200)},
        "20일선 이격 90% 이하": C / ma[20] <= 0.90, "20일선 이격 85% 이하": C / ma[20] <= 0.85,
        "20일선 이격 110% 이상": C / ma[20] >= 1.10,
        "60일선 이격 80% 이하": C / ma[60] <= 0.80,
        "200일선 이격 70% 이하": C / ma[200] <= 0.70,
        "정배열(5>20>60>120)": (ma[5] > ma[20]) & (ma[20] > ma[60]) & (ma[60] > ma[120]),
        "역배열(5<20<60<120)": (ma[5] < ma[20]) & (ma[20] < ma[60]) & (ma[60] < ma[120]),
        "20일선 상승 중": ma[20] > ma[20].shift(5), "20일선 하락 중": ma[20] < ma[20].shift(5),
        "200일선 상승 중": ma[200] > ma[200].shift(20), "200일선 하락 중": ma[200] < ma[200].shift(20),
        "5·20 골든크로스(3일 내)": cross(ma[5], ma[20], 3),
        "20·60 골든크로스(5일 내)": cross(ma[20], ma[60], 5),
        "5·20 데드크로스(3일 내)": cross(ma[20], ma[5], 3),
        "이평선 밀집(5·20·60 차이 2%↓)": spread <= 0.02,
        "20일선 지지(눌림 후 위 마감)": (Lo <= ma[20]) & (C > ma[20]) & (ma[20] > ma[20].shift(5)),
        "60일선 지지": (Lo <= ma[60]) & (C > ma[60]) & (ma[60] > ma[60].shift(5)),
        "200일선 지지": (Lo <= ma[200]) & (C > ma[200]),
        "20일선 돌파(오늘)": (C > ma[20]) & (pc <= ma[20].shift(1)),
        "60일선 돌파(오늘)": (C > ma[60]) & (pc <= ma[60].shift(1)),
        # 추세·과매도·변동성·거래량
        "5일 -10% 이하": C / C.shift(5) - 1 <= -0.10, "5일 -15% 이하": C / C.shift(5) - 1 <= -0.15,
        "20일 -20% 이하": C / C.shift(20) - 1 <= -0.20, "20일 -30% 이하": C / C.shift(20) - 1 <= -0.30,
        "20일 +20% 이상": C / C.shift(20) - 1 >= 0.20,
        "RSI 30 이하": rsi <= 30, "RSI 20 이하": rsi <= 20, "RSI 70 이상": rsi >= 70,
        "거래량 2배↑": volr >= 2, "거래량 3배↑": volr >= 3, "거래량 절반↓": volr <= 0.5,
        "볼린저 밴드 수축(120일 최저 10%)": bbw <= bbw.rolling(120).quantile(0.1),
        "변동성 큼(ATR 4%↑)": atr / C >= 0.04, "변동성 매우 큼(ATR 6%↑)": atr / C >= 0.06,
        "52주 신저가 근처(5% 이내)": C <= 1.05 * C.rolling(252).min(),
        "52주 신고가 근처(3% 이내)": C >= 0.97 * C.rolling(252).max(),
    }
    mkt = {
        "시장 5일 -5% 이하": (spx / spx.shift(5) - 1 <= -0.05),
        "시장 20일 -10% 이하": (spx / spx.shift(20) - 1 <= -0.10),
        "시장 200일선 아래": spx < spx_ma200,
    }
    for k, s in mkt.items():
        cond[k] = pd.DataFrame(np.repeat(s.values[:, None], C.shape[1], axis=1), index=C.index, columns=C.columns)

    fwd = C.shift(-5) / C - 1
    touch = H.rolling(5).max().shift(-5) / C - 1
    valid = (C.index >= "2016-01-01") & (C.index <= C.index[-6])
    rows = ma[200].notna().values & fwd.notna().values & valid[:, None]
    y = (fwd.values >= 0.10)[rows]
    yt = (touch.values >= 0.10)[rows]
    day_idx = np.repeat(np.arange(len(C.index))[:, None], C.shape[1], axis=1)[rows]
    years = C.index.year.values[day_idx]
    weeks = (C.index.isocalendar().year.values * 100 + C.index.isocalendar().week.values)[day_idx]
    train = years <= 2021
    nweeks = len(np.unique(weeks))
    print("samples", rows.sum(), "base", y.mean(), "touch", yt.mean(), "weeks", nweeks)

    names = list(cond)
    B = np.stack([mk(cond[k]).values[rows] for k in names])  # (조건 수, 표본 수)
    P = np.packbits(B, axis=1)
    Py, Pt = np.packbits(y), np.packbits(train)
    pc8 = np.array([bin(i).count("1") for i in range(256)], dtype=np.int64)
    cnt = lambda a: int(pc8[a].sum())
    min_n = 2 * nweeks  # 주 평균 2건 이상

    def score(idx):
        m = P[idx[0]]
        for j in idx[1:]:
            m = m & P[j]
        n = cnt(m)
        if n < min_n:
            return None
        h = cnt(m & Py)
        ntr = cnt(m & Pt)
        htr = cnt(m & Py & Pt)
        return n, h, ntr, htr

    res = []
    single = []
    riser = y
    for i, k in enumerate(names):
        b = B[i]
        single.append({"c": k, "share_in_risers": round(float(b[riser].mean()) * 100, 1),
                       "share_in_others": round(float(b[~riser].mean()) * 100, 1),
                       "n": int(b.sum()), "prob": round(float(y[b].mean()) * 100, 2) if b.any() else None,
                       "touch": round(float(yt[b].mean()) * 100, 2) if b.any() else None})
    for r in (1, 2, 3):
        for idx in itertools.combinations(range(len(names)), r):
            sc = score(idx)
            if sc is None:
                continue
            n, h, ntr, htr = sc
            res.append((h / n, idx, n, h, ntr, htr))
        print("done size", r, len(res))
    res.sort(key=lambda x: -x[0])
    top = []
    for p, idx, n, h, ntr, htr in res[:400]:
        m = np.ones(len(y), bool)
        for j in idx:
            m &= B[j]
        wk = np.unique(weeks[m])
        yrs = pd.Series(y[m]).groupby(years[m]).mean().round(3).to_dict()
        top.append({"conds": [names[j] for j in idx], "n": n, "per_week": round(n / nweeks, 2),
                    "weeks_with_signal": int(len(wk)), "prob": round(p * 100, 1),
                    "touch": round(float(yt[m].mean()) * 100, 1),
                    "train_prob": round(htr / ntr * 100, 1) if ntr else None, "train_n": ntr,
                    "test_prob": round((h - htr) / (n - ntr) * 100, 1) if n - ntr else None, "test_n": n - ntr,
                    "by_year": {str(k): v for k, v in yrs.items()}})
    # 특정 폭락 시기에만 몰리지 않고 꾸준히 나오는 조합 (150주 이상에서 발생)
    spread_top = []
    for p, idx, n, h, ntr, htr in res:
        if len(spread_top) >= 60:
            break
        m = np.ones(len(y), bool)
        for j in idx:
            m &= B[j]
        wk = len(np.unique(weeks[m]))
        if wk < 150:
            continue
        yrs = pd.Series(y[m]).groupby(years[m]).mean().round(3).to_dict()
        spread_top.append({"conds": [names[j] for j in idx], "n": n, "per_week": round(n / nweeks, 2),
                           "weeks_with_signal": int(wk), "prob": round(p * 100, 1),
                           "touch": round(float(yt[m].mean()) * 100, 1),
                           "train_prob": round(htr / ntr * 100, 1) if ntr else None,
                           "test_prob": round((h - htr) / (n - ntr) * 100, 1) if n - ntr else None,
                           "by_year": {str(k): v for k, v in yrs.items()}})
    out = {"spread_top": spread_top, "samples": int(rows.sum()), "weeks": int(nweeks), "base": round(float(y.mean()) * 100, 2),
           "base_touch": round(float(yt.mean()) * 100, 2), "risers": int(y.sum()),
           "single": sorted(single, key=lambda x: -(x["prob"] or 0)), "top": top,
           "range": [str(C.index[0].date()), str(C.index[-1].date())]}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print("saved")


if __name__ == "__main__":
    main()
