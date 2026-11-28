"""스윙 규칙 검증 (research/swing_events.json.gz, 오프라인)

- 생존편향 보정: 실적 발표 날짜에 실제로 S&P 500에 들어 있던 종목만 인정
  (research/sp500_membership.csv = github.com/fja05680/sp500 의 편입·편출 기록, 티커 변경은 ALIAS로 연결)
  지금은 지수에 없는 종목(편출·상장폐지)의 과거 사건은 자료에 없어 빠져 있음 → 수를 기록
- 학습 2016~2022 / 검증 2023~ 로 나눠, 규칙 선택은 학습 기간만 보고 정함
"""
import csv
import gzip
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
EVENTS = os.path.join(HERE, "..", "research", "swing_events.json.gz")
MEMBERS = os.path.join(HERE, "..", "research", "sp500_membership.csv")
SPLIT = "2023-01-01"  # 이 날짜 전 = 학습, 이후 = 검증

# 지금 티커: 예전 티커 (같은 회사)
ALIAS = {"BNY": ["BK"], "FISV": ["FI"], "CPAY": ["FLT"], "DOC": ["PEAK", "HCP"], "COR": ["ABC"], "EG": ["RE"],
         "RVTY": ["PKI"], "GEN": ["NLOK", "SYMC"], "BALL": ["BLL"], "ELV": ["ANTM"], "META": ["FB"], "WTW": ["WLTW"],
         "VTRS": ["MYL"], "RTX": ["UTX"], "TT": ["IR"], "HWM": ["ARNC"], "J": ["JEC"], "TFC": ["BBT"], "GL": ["TMK"],
         "LHX": ["HRS"], "DD": ["DWDP"], "BKR": ["BHGE"], "LIN": ["PX"], "MRSH": ["MMC"]}

# 고치기 전 규칙 (비교용)
OLD = {"excl": {"ma50": -10, "pre20": -10, "hi52": -20}, "hold": 20, "stop": 15}
# 새 규칙: 학습 기간(생존편향 보정)에서 고름 — 제외 조건 없음이 가장 좋았고(초과수익 +1.31%p vs 3가지 제외 +0.98%p),
# 보유 20일이 10·40일보다 좋았음. 손절은 '없음'(+1.31)과 -20%(+1.13)의 차이가 작아 위험 관리용 비상 손절 -20%.
NEW = {"excl": {}, "hold": 20, "stop": 20}  # 자료에 현실 보정 값이 없을 때의 기본 새 규칙
# 학습 기간에서 고를 후보 (적게): 제외 조건 없음/3가지 × 손절 없음/-15%/-20%, 보유 20일
CANDS = [{"excl": e, "hold": 20, "stop": st} for e in ({}, OLD["excl"]) for st in (0, 15, 20)]
BASE = {"r0": 3, "sur": 0, "vr": 2, "clv": 0.5, "rev": 10}

# 급등 점수 — 처음 것(ORIG_SCORE)은 전체 기간(검증 포함)을 보고 만든 것이라 검증 성과가 부풀려졌을 수 있음.
# 그래서 학습 기간(2016~2022) 신호만으로 다시 정함(derive_score): 후보 특징(실제 신호에서도 계산되는 값)마다
# 학습 신호의 67·80·90% 분위수를 문턱 후보로 두고, 'S&P 대비 초과수익'을 학습 평균보다 가장 많이 올리는 문턱을 고름
# (문턱 이상 신호 40건 이상). 올리는 폭이 +0.3%p 이상인 특징만 남기고(최대 6개) 각 1점. 검증 기간은 보지 않음.
ORIG_SCORE = [{"f": "vol60", "t": 35}, {"f": "r0", "t": 10}, {"f": "rev", "t": 30},
              {"f": "sur", "t": 20}, {"f": "vr", "t": 5}, {"f": "mo6", "t": 50}]
SCORE_FEATS = ["vol60", "r0", "rev", "sur", "vr", "mo6", "gap", "clv", "hi52", "ma50", "pre20"]
PICK_K = 3  # 사이트에 기본으로 보여 줄 점수 (주인 결정: 3점 이상만)


def score_of(d, feats):
    return sum((d[z["f"]] >= z["t"]).astype(int) for z in feats)


def derive_score(tr, rule):
    """학습 기간 신호(tr)만으로 급등 점수의 특징·문턱을 고름"""
    tr = tr.dropna(subset=[col(f"f{rule['hold']}")])
    ex = pd.Series(trade_ret(tr, rule) - tr[col(f"m{rule['hold']}")].to_numpy(dtype=float), index=tr.index)
    base = float(ex.mean())
    out = []
    for f in SCORE_FEATS:
        v = tr[f].dropna()
        best = None
        for q in (67, 80, 90):
            t = round(float(np.percentile(v, q)), 1)
            m = tr[f] >= t
            if m.sum() < 40:
                continue
            lift = float(ex[m].mean()) - base
            if best is None or lift > best["lift"]:
                best = {"f": f, "t": t, "q": q, "n": int(m.sum()), "lift": round(lift, 2)}
        if best and best["lift"] >= 0.3:
            out.append(best)
    out.sort(key=lambda z: -z["lift"])
    return out[:6]


def load_members():
    iv = {}
    for r in csv.DictReader(open(MEMBERS)):
        iv.setdefault(r["ticker"], []).append((r["start_date"], r["end_date"] or "9999"))
    last = max(e if e != "9999" else s for v in iv.values() for s, e in v)
    return iv, last


def is_member(iv, last, s, d):
    if d > last:  # 기록이 끝난 뒤 = 지금 구성 종목으로 봄
        return True
    for t in [s] + ALIAS.get(s, []):
        for a, b in iv.get(t, []):
            if a <= d < b:
                return True
    return False


def events():
    d = pd.DataFrame(json.load(gzip.open(EVENTS, "rt")))
    iv, last = load_members()
    d["pit"] = [is_member(iv, last, s, x) for s, x in zip(d.s, d.d)]
    d["yr"] = d.d.str[:4]
    d["train"] = d.d < SPLIT
    d["st"] = (d.vol60 >= 35).astype(int) + (d.r0 >= 10).astype(int) + (d.rev >= 30).astype(int) + \
        (d.sur >= 20).astype(int) + (d.vr >= 5).astype(int) + (d.mo6 >= 50).astype(int)
    # 그 시기 지수에 있었지만 지금은 빠진 종목 수(자료 없음)
    cur = set(d.s)
    gone = {t for t, v in iv.items() if any(b >= "2016-06-01" and b != "9999" for a, b in v)
            and t not in cur and not any(t in al for al in ALIAS.values())}
    return d, len(gone)


def mask(d, rule):
    m = (d.r0 >= BASE["r0"]) & (d.sur > BASE["sur"]) & (d.vr >= BASE["vr"]) & (d.clv >= BASE["clv"]) & (d.rev >= BASE["rev"])
    for k, v in rule["excl"].items():
        m &= d[k] > v
    return m


REAL = False  # True = 현실 보정 값(k 접두어) 사용


def col(name):
    return ("k" + name) if REAL else name


def trade_ret(x, rule):
    h, st = rule["hold"], rule["stop"]
    if REAL:  # 손절선을 깬 다음 날 시가에 매도 (갭 반영)
        return x[f"ksx{st}_{h}"].to_numpy(dtype=float) if st else x[f"kf{h}"].to_numpy(dtype=float)
    r = x[f"f{h}"].to_numpy(dtype=float)
    if st:
        r = np.where(x[f"dd{h}"].to_numpy(dtype=float) <= -st, -st, r)
    return r


def summ(x, rule):
    h = rule["hold"]
    x = x.dropna(subset=[col(f"f{h}")] + ([f"ksx{rule['stop']}_{h}"] if REAL and rule["stop"] else []))
    if not len(x):
        return {"n": 0}
    r = trade_ret(x, rule)
    ex = r - x[col(f"m{h}")].to_numpy(dtype=float)
    dd = x[col(f"dd{h}")]
    return {"n": int(len(x)), "avg": round(float(r.mean()), 2), "med": round(float(np.median(r)), 2),
            "win": round(float((r > 0).mean()) * 100), "ex": round(float(ex.mean()), 2),
            "stop": round(float((dd <= -rule["stop"]).mean()) * 100, 1) if rule["stop"] else 0.0,
            "dd_med": round(float(dd.median()), 1), "dd_worst": round(float(dd.min()), 1),
            "worst": round(float(r.min()), 1), "best": round(float(r.max()), 1),
            "big": round(float((x[col(f"mx{h}")] >= 15).mean()) * 100)}


def peak_days(x):
    """진입 뒤 20거래일 안 최고가까지 걸린 거래일.
    swing_events에 pk20(정확한 날)이 있으면 그것을, 없으면 mx5·mx10·mx20으로 구간(1~5, 6~10, 11~20일)만 추정"""
    mx, pk = col("mx20"), col("pk20")
    x = x.dropna(subset=[mx])
    if not len(x):
        return None
    if pk in x and x[pk].notna().mean() > 0.9:
        p = x[pk].dropna()
        q = [int(np.percentile(p, k)) for k in (25, 50, 75)]
        return {"n": int(len(p)), "exact": True, "q25": [q[0], q[0]], "q50": [q[1], q[1]], "q75": [q[2], q[2]],
                "nohigh": round(float((x[mx] <= 0).mean()) * 100)}
    b = np.where(x.mx5 >= x.mx20, 5, np.where(x.mx10 >= x.mx20, 10, 20))  # (보정 전 자료만 해당)
    lo = {5: 1, 10: 6, 20: 11}
    srt = np.sort(b)
    qs = {}
    for k in (25, 50, 75):
        v = int(srt[min(len(srt) - 1, int(len(srt) * k / 100))])
        qs[f"q{k}"] = [lo[v], v]
    share = {f"{lo[v]}~{v}": round(float((b == v).mean()) * 100) for v in (5, 10, 20)}
    return {"n": int(len(x)), "exact": False, **qs, "share": share, "nohigh": round(float((x[mx] <= 0).mean()) * 100)}


def compare(d, new):
    pit = d[d.pit]
    out = {}
    for name, rule in (("old", OLD), ("new", new)):
        x = pit[mask(pit, rule)]
        out[name] = {"train": summ(x[x.train], rule), "test": summ(x[~x.train], rule), "all": summ(x, rule),
                     "years": {y: summ(g, rule) for y, g in x.groupby("yr")},
                     "nopit_test": summ(d[mask(d, rule) & ~d.train], rule)}
    return out


def run():
    global REAL
    d, gone = events()
    REAL = "kf20" in d and d.kf20.notna().mean() > 0.5
    pit = d[d.pit]
    out = {"split": SPLIT, "range": [d.d.min(), d.d.max()], "events": int(len(d)), "events_pit": int(len(pit)),
           "dropped_not_member": int((~d.pit).sum()), "gone_tickers": gone, "realistic": bool(REAL), "old": OLD}
    # 1) 보정 전 방식(반응일 종가 진입, 손절가 체결) — 비교용
    REAL = False
    out["cmp_naive"] = compare(d, NEW)
    REAL = out["realistic"]
    # 2) 새 규칙은 학습 기간 성과(S&P 대비)만 보고 후보 중에서 고름
    new = NEW
    if REAL:
        tr = pit[pit.train]
        out["cands"] = [{"rule": c, "train": summ(tr[mask(tr, c)], c)} for c in CANDS]
        new = max(out["cands"], key=lambda z: z["train"].get("ex", -99))["rule"]
        lag = pit[mask(pit, new)].lag.dropna()
        out["lag"] = {"n": int(len(lag)), "same_day": round(float((lag == 0).mean()) * 100),
                      "med": float(lag.median()), "p75": float(lag.quantile(.75))}
    out["new"] = new
    out["cmp"] = compare(d, new)
    base_rule = {"excl": {}, "hold": 20, "stop": 0}
    out["base"] = {"train": summ(pit[pit.train], base_rule), "test": summ(pit[~pit.train], base_rule)}
    # 새 규칙이 검증 기간에서 전 규칙보다 나쁘면 전 규칙 유지
    o, n = out["cmp"]["old"]["test"], out["cmp"]["new"]["test"]
    out["adopted"] = "new" if (n["ex"] >= o["ex"] and n["avg"] >= o["avg"]) else "old"
    rule = new if out["adopted"] == "new" else OLD
    out["used"] = rule
    x = pit[mask(pit, rule)]
    # 급등 점수: 학습 기간 신호만으로 다시 정하고, 처음 점수(전체 기간을 보고 만든 것)와 나란히 비교
    feats = derive_score(x[x.train], rule)
    x = x.assign(st0=x.st, st=score_of(x, feats))
    out["score"] = {"feat": feats, "k": PICK_K, "orig": ORIG_SCORE, "max": len(feats)}
    out["strength"], out["strength_orig"] = {}, {}
    for k in range(5):
        for key, c in (("strength", "st"), ("strength_orig", "st0")):
            g = x[x[c] >= k]
            out[key][str(k)] = {"train": summ(g[g.train], rule), "test": summ(g[~g.train], rule)}
    pk = x[x.st >= PICK_K]
    po = x[x.st0 >= PICK_K]
    out["pick"] = {"k": PICK_K, "train": summ(pk[pk.train], rule), "test": summ(pk[~pk.train], rule),
                   "years": {y: summ(g, rule) for y, g in pk.groupby("yr")},
                   "orig_train": summ(po[po.train], rule), "orig_test": summ(po[~po.train], rule)}
    # 학습 기간 점수가 검증에서도 S&P를 이겼는지 (못 이겨도 정직한 쪽인 학습 기간 점수를 쓰고 사이트에 그대로 표시)
    out["pick"]["beats"] = bool(out["pick"]["test"].get("ex", -99) > 0)
    out["peak"] = {"all": peak_days(x), "pick": peak_days(pk)}
    for k in range(4):
        g = x[x.st.clip(upper=3) == k]
        out["peak"][str(k)] = peak_days(g) if len(g) >= 30 else None
    return out


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=1))
