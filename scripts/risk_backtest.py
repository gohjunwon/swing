"""손절 줄이기 검증 (오프라인) — research/swing_risk_data.json.gz (Actions에서 받은 가격 경로) + swing_events
후보 경고마다 문턱은 학습(2016~2022)에서만 고르고, 검증(2023~)에서 판정:
  '경고 붙은 신호를 빼면' 검증 손절 비율이 줄고 평균·S&P 대비 초과수익이 줄지 않을 때만 채택(급등 점수 3점↑·전체 신호 둘 다).
결과: docs/data/risk.json (사이트 표), 채택된 경고는 collect.py가 실제 신호 카드에 배지로 붙임.
"""
import gzip
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as B  # noqa: E402

DATA = os.path.join(HERE, "..", "research", "swing_risk_data.json.gz")
OUT = os.path.join(HERE, "..", "docs", "data", "risk.json")
HOLD, STOP = 20, 15

# FOMC 금리 결정일(회의 둘째 날, 긴급 회의 포함) — federalreserve.gov 회의 일정(2016~2027)
FOMC = """2016-01-27 2016-03-16 2016-04-27 2016-06-15 2016-07-27 2016-09-21 2016-11-02 2016-12-14
2017-02-01 2017-03-15 2017-05-03 2017-06-14 2017-07-26 2017-09-20 2017-11-01 2017-12-13
2018-01-31 2018-03-21 2018-05-02 2018-06-13 2018-08-01 2018-09-26 2018-11-08 2018-12-19
2019-01-30 2019-03-20 2019-05-01 2019-06-19 2019-07-31 2019-09-18 2019-10-30 2019-12-11
2020-01-29 2020-03-03 2020-03-16 2020-04-29 2020-06-10 2020-07-29 2020-09-16 2020-11-05 2020-12-16
2021-01-27 2021-03-17 2021-04-28 2021-06-16 2021-07-28 2021-09-22 2021-11-03 2021-12-15
2022-01-26 2022-03-16 2022-05-04 2022-06-15 2022-07-27 2022-09-21 2022-11-02 2022-12-14
2023-02-01 2023-03-22 2023-05-03 2023-06-14 2023-07-26 2023-09-20 2023-11-01 2023-12-13
2024-01-31 2024-03-20 2024-05-01 2024-06-12 2024-07-31 2024-09-18 2024-11-07 2024-12-18
2025-01-29 2025-03-19 2025-05-07 2025-06-18 2025-07-30 2025-09-17 2025-10-29 2025-12-10
2026-01-28 2026-03-18 2026-04-29 2026-06-17 2026-07-29 2026-09-16 2026-10-28 2026-12-09
2027-01-27 2027-03-17 2027-04-28 2027-06-09 2027-07-28 2027-09-15 2027-11-17""".split()
# CPI 발표일 — bls.gov CPI 보도자료 기록·일정(2016~2027, 2025년 10월분은 미발표)
CPI = """2016-01-20 2016-02-19 2016-03-16 2016-04-14 2016-05-17 2016-06-16 2016-07-15 2016-08-16 2016-09-16 2016-10-18 2016-11-17 2016-12-15
2017-01-18 2017-02-15 2017-03-15 2017-04-14 2017-05-12 2017-06-14 2017-07-14 2017-08-11 2017-09-14 2017-10-13 2017-11-15 2017-12-13
2018-01-12 2018-02-14 2018-03-13 2018-04-11 2018-05-10 2018-06-12 2018-07-12 2018-08-10 2018-09-13 2018-10-11 2018-11-14 2018-12-12
2019-01-11 2019-02-13 2019-03-12 2019-04-10 2019-05-10 2019-06-12 2019-07-11 2019-08-13 2019-09-12 2019-10-10 2019-11-13 2019-12-11
2020-01-14 2020-02-13 2020-03-11 2020-04-10 2020-05-12 2020-06-10 2020-07-14 2020-08-12 2020-09-11 2020-10-13 2020-11-12 2020-12-10
2021-01-13 2021-02-10 2021-03-10 2021-04-13 2021-05-12 2021-06-10 2021-07-13 2021-08-11 2021-09-14 2021-10-13 2021-11-10 2021-12-10
2022-01-12 2022-02-10 2022-03-10 2022-04-12 2022-05-11 2022-06-10 2022-07-13 2022-08-10 2022-09-13 2022-10-13 2022-11-10 2022-12-13
2023-01-12 2023-02-14 2023-03-14 2023-04-12 2023-05-10 2023-06-13 2023-07-12 2023-08-10 2023-09-13 2023-10-12 2023-11-14 2023-12-12
2024-01-11 2024-02-13 2024-03-12 2024-04-10 2024-05-15 2024-06-12 2024-07-11 2024-08-14 2024-09-11 2024-10-10 2024-11-13 2024-12-11
2025-01-15 2025-02-12 2025-03-12 2025-04-10 2025-05-13 2025-06-11 2025-07-15 2025-08-12 2025-09-11 2025-10-24 2025-12-18
2026-01-13 2026-02-13 2026-03-11 2026-04-10 2026-05-12 2026-06-10 2026-07-14 2026-08-12 2026-09-11 2026-10-14 2026-11-10 2026-12-10
2027-01-13 2027-02-11 2027-03-10 2027-04-13 2027-05-12 2027-06-10 2027-07-14 2027-08-11 2027-09-14 2027-10-14 2027-11-10 2027-12-10""".split()
# 주의: 2016-01-20(2015년 12월분)은 BLS 기록 페이지 목록 밖이라 일반 일정(셋째 주 수요일)으로 넣음


def sim(p, stop=STOP, trail=None, time_stop=None, close_stop=False):
    """p = 진입일(0)~40일 [시가,고가,저가,종가] (진입 종가 대비 %). 20거래일 보유.
    stop: 진입가 대비 -stop% (저가가 닿으면 다음 날 시가 매도), close_stop: 종가 기준
    trail: 보유 중 최고 종가 대비 -trail% (저가 닿으면 다음 날 시가)
    time_stop: (k, x) — k일째 종가가 x% 미만이면 그날 종가 매도
    반환 (수익률, 손절 여부)"""
    hw = 0.0
    for k in range(1, HOLD):
        o, h, lo, c = p[k]
        lo = lo if lo is not None else c
        ref = c if close_stop else lo
        hit = stop and ref is not None and ref <= -stop
        if trail and lo is not None and (1 + lo / 100) <= (1 + hw / 100) * (1 - trail / 100):
            hit = True
        if hit:
            px = p[k + 1][0] if p[k + 1][0] is not None else p[k + 1][3]
            return px, True
        if time_stop and k == time_stop[0] and c < time_stop[1]:
            return c, True
        if c is not None:
            hw = max(hw, c)
    return p[HOLD][3], False


def load():
    d, _ = B.events()
    z = json.load(gzip.open(DATA, "rt"))
    d = d[B.mask(d, B.NEW) & d.pit].copy()
    d["key"] = d.s + "|" + d.d
    d = d[d.key.isin(z["paths"])]
    d["path"] = [z["paths"][k]["p"] for k in d.key]
    d["ik"] = [z["paths"][k]["ik"] for k in d.key]
    d["chase"] = [z["paths"][k]["chase"] for k in d.key]
    d = d[[len(p) > HOLD for p in d.path]].copy()
    st = json.load(open(os.path.join(HERE, "..", "docs", "data", "stats.json")))
    d["score"] = B.score_of(d, st["score"]["feat"])
    # 시장 추세: 진입일 S&P 500 종가 vs 50·200일 이동평균
    spx = pd.Series(z["spx"], index=pd.to_datetime(z["dates"])).dropna()
    ma50, ma200 = spx.rolling(50).mean(), spx.rolling(200).mean()
    ix = pd.to_datetime(d.ik)
    d["u50"] = (spx.reindex(ix).to_numpy() < ma50.reindex(ix).to_numpy())
    d["u200"] = (spx.reindex(ix).to_numpy() < ma200.reindex(ix).to_numpy())
    # 거시 일정: 진입 다음 날~20거래일 안 (거래일 = 가격 자료 날짜)
    dates = pd.DatetimeIndex(pd.to_datetime(z["dates"]))
    pos = dates.searchsorted(ix)
    end = [dates[min(len(dates) - 1, i + HOLD)] for i in pos]

    def cnt(ev, a_off=1, b_off=HOLD):
        evd = pd.to_datetime(pd.Series(ev)).sort_values().to_numpy()
        out = []
        for i in pos:
            a = dates[min(len(dates) - 1, i + a_off)]
            b = dates[min(len(dates) - 1, i + b_off)]
            out.append(int(((evd >= a.to_datetime64()) & (evd <= b.to_datetime64())).sum()))
        return np.array(out)
    d["fomc20"], d["cpi20"] = cnt(FOMC), cnt(CPI)
    d["fomc5"], d["cpi5"] = cnt(FOMC, 1, 5), cnt(CPI, 1, 5)
    # 같은 업종 초대형주 실적: 그 업종에서 앞뒤 45일 실적 이벤트 중 거래대금 상위 3위 안 종목의 반응일이 보유 기간 안
    allev, _ = B.events()
    allev["dv"] = [z["dv"].get(f"{s}|{x}") for s, x in zip(allev.s, allev.d)]
    allev = allev.dropna(subset=["dv"])
    allev["dt"] = pd.to_datetime(allev.d)
    mega = []
    for sec, g in allev.groupby("sec"):
        g = g.sort_values("dt")
        t, v = g.dt.to_numpy(), g.dv.to_numpy()
        for j in range(len(g)):
            w = np.abs((t - t[j]).astype("timedelta64[D]").astype(int)) <= 45
            if (v[w] > v[j]).sum() < 3:
                mega.append((sec, t[j], g.s.iloc[j]))
    mg = pd.DataFrame(mega, columns=["sec", "dt", "s"])
    d["mega"] = [int(((mg.sec == sec) & (mg.s != s) & (mg.dt > np.datetime64(ix_)) & (mg.dt <= np.datetime64(e))).sum())
                 for sec, s, ix_, e in zip(d.sec, d.s, ix, end)]
    return d


def summ(x, ret, stopped):
    if not len(x):
        return {"n": 0}
    r = ret[x.index].to_numpy()
    ex = r - x.km20.to_numpy(dtype=float)
    return {"n": int(len(x)), "stop": round(float(stopped[x.index].mean()) * 100, 1), "avg": round(float(r.mean()), 2),
            "med": round(float(np.median(r)), 2), "win": round(float((r > 0).mean()) * 100), "ex": round(float(ex.mean()), 2)}


def run():
    d = load()
    base = d.path.apply(lambda p: sim(p))
    d["ret"], d["stopped"] = base.str[0].astype(float), base.str[1].astype(bool)
    tr, te = d[d.train], d[~d.train]
    groups = {"pick": d.score >= 3, "all": pd.Series(True, index=d.index)}

    def block(flag_or_rets):
        """flag(경고) → 경고 없는 신호만 / 또는 (ret, stopped) 대체 청산"""
        out = {}
        for gname, gm in groups.items():
            for per, pm in (("train", d.train), ("test", ~d.train)):
                x = d[gm & pm]
                if isinstance(flag_or_rets, tuple):
                    out[f"{gname}_{per}"] = summ(x, *flag_or_rets)
                else:
                    f = flag_or_rets
                    out[f"{gname}_{per}"] = summ(x[~f[x.index]], d.ret, d.stopped)
                    out[f"{gname}_{per}_flag"] = summ(x[f[x.index]], d.ret, d.stopped)
        return out

    res = {"baseline": block((d.ret, d.stopped)), "filters": [], "exits": []}
    # 후보 경고(문턱 후보) — 학습 기간 '전체 신호'에서 고름: 경고 신호를 빼서 손절이 가장 많이 줄고 평균·초과수익이 줄지 않는 것
    fam = {
        "market": [("S&P 500이 50일선 아래", d.u50), ("S&P 500이 200일선 아래", d.u200),
                   ("S&P 500이 50일선·200일선 둘 다 아래", d.u50 & d.u200), ("S&P 500이 50일선 또는 200일선 아래", d.u50 | d.u200)],
        "chase": [(f"진입가가 반응일 종가보다 +{t}% 넘게 높음", d.chase > t) for t in (3, 5, 10)],
        "macro": [("20일 안 FOMC", d.fomc20 > 0), ("20일 안 CPI 2번", d.cpi20 >= 2),
                  ("5일 안 FOMC", d.fomc5 > 0), ("5일 안 CPI", d.cpi5 > 0), ("5일 안 FOMC 또는 CPI", (d.fomc5 + d.cpi5) > 0)],
        "mega": [("20일 안 같은 업종 초대형주 실적", d.mega > 0), ("20일 안 같은 업종 초대형주 실적 2건↑", d.mega >= 2)],
        "vol": [("변동성 41%↑(급등 점수 항목)", d.vol60 >= 41.2)],
    }
    bt = summ(tr, d.ret, d.stopped)
    for fname, cands in fam.items():
        best, rows = None, []
        for label, f in cands:
            f = pd.Series(np.asarray(f, dtype=bool), index=d.index)
            s = summ(tr[~f[tr.index]], d.ret, d.stopped)
            ok = s["n"] >= 0.5 * bt["n"] and s["avg"] >= bt["avg"] and s["ex"] >= bt["ex"]
            gain = bt["stop"] - s["stop"]
            rows.append({"label": label, "train_all": s, "ok": ok})
            if ok and gain > 0 and (best is None or gain > best[0]):
                best = (gain, label, f)
        if best is None:  # 학습에서 조건 맞는 문턱 없음 → 손절을 가장 많이 줄인 후보를 참고로 검증
            label, f = max(((lb, pd.Series(np.asarray(f, dtype=bool), index=d.index)) for lb, f in cands),
                           key=lambda z: bt["stop"] - summ(tr[~z[1][tr.index]], d.ret, d.stopped)["stop"])
            chosen_ok = False
        else:
            _, label, f = best
            chosen_ok = True
        b = block(f)
        bl = res["baseline"]
        adopt = chosen_ok and all(
            b[f"{g}_test"]["n"] >= 0.5 * bl[f"{g}_test"]["n"] and b[f"{g}_test"]["stop"] < bl[f"{g}_test"]["stop"]
            and b[f"{g}_test"]["avg"] >= bl[f"{g}_test"]["avg"] and b[f"{g}_test"]["ex"] >= bl[f"{g}_test"]["ex"]
            for g in groups)
        res["filters"].append({"fam": fname, "label": label, "train_ok": chosen_ok, "adopt": adopt,
                               "share_test": round(float(f[~d.train].mean()) * 100), **b, "cands": rows})
    # 변동성 큰 종목 절반 비중: 같은 돈(경고 없는 1, 경고 0.5)일 때 손익 합과 투입금 대비 수익
    v = d.vol60 >= 41.2
    res["half"] = {}
    for gname, gm in groups.items():
        for per, pm in (("train", d.train), ("test", ~d.train)):
            x = d[gm & pm]
            w = np.where(v[x.index], 0.5, 1.0)
            r = x.ret.to_numpy()
            stops = x.stopped.to_numpy()
            res["half"][f"{gname}_{per}"] = {
                "n": int(len(x)), "nvol": int(v[x.index].sum()),
                "vol_stop": round(float(x.stopped[v[x.index]].mean()) * 100, 1) if v[x.index].any() else None,
                "eq_sum": round(float(r.sum()), 1), "half_sum": round(float((r * w).sum()), 1),
                "eq_per": round(float(r.mean()), 2), "half_per": round(float((r * w).sum() / w.sum()), 2),
                "eq_stoploss": round(float(r[stops].sum()), 1), "half_stoploss": round(float((r * w)[stops].sum()), 1)}
    # 다른 청산 방법 (학습에서 고르고 검증에서 판정)
    exits = [("손절 -10%", dict(stop=10)), ("손절 -15%(지금)", dict(stop=15)), ("손절 -20%", dict(stop=20)),
             ("손절 없음", dict(stop=0)), ("종가 기준 손절 -15%", dict(stop=15, close_stop=True)),
             ("추적 손절 -10%(최고 종가 대비)", dict(stop=15, trail=10)), ("추적 손절 -15%", dict(stop=15, trail=15)),
             ("시간 손절: 10일째 손실이면 매도", dict(stop=15, time_stop=(10, 0))),
             ("시간 손절: 5일째 -5% 아래면 매도", dict(stop=15, time_stop=(5, -5)))]
    for label, kw in exits:
        rr = d.path.apply(lambda p: sim(p, **kw))
        b = block((rr.str[0].astype(float), rr.str[1].astype(bool)))
        bl = res["baseline"]
        b["adopt"] = all(b[f"{g}_{per}"]["stop"] < bl[f"{g}_{per}"]["stop"] and b[f"{g}_{per}"]["avg"] >= bl[f"{g}_{per}"]["avg"]
                         and b[f"{g}_{per}"]["ex"] >= bl[f"{g}_{per}"]["ex"] for g in ("all", "pick") for per in ("train", "test")) \
            and label != "손절 -15%(지금)"
        res["exits"].append({"label": label, **b})
    res["guidance"] = "애널리스트 다음 분기·내년 EPS 추정치의 과거 변화 기록이 없어(야후는 현재값만 제공) 검증하지 못함"
    res["adopted"] = [f["fam"] for f in res["filters"] if f["adopt"]]
    # 사이트 카드 경고 문턱 (채택된 것만)
    res["warn"] = {}
    for f in res["filters"]:
        if f["adopt"] and f["fam"] == "chase":
            res["warn"]["chase"] = float(f["label"].split("+")[1].split("%")[0])
    res["note"] = {"stop_def": "보유 20거래일 중 실제로 손절 매도한 비율", "split": B.SPLIT}
    return res


if __name__ == "__main__":
    r = run()
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps({k: r[k] for k in ("baseline", "adopted")}, ensure_ascii=False, indent=1))
    for f in r["filters"]:
        print(f["fam"], f["label"], "train_ok", f["train_ok"], "adopt", f["adopt"], "share", f["share_test"])
        for g in ("pick_test", "all_test", "all_train"):
            print("   ", g, f[g], "| flagged", f[g + "_flag"])
    for e in r["exits"]:
        print(e["label"], e["adopt"])
        for g in ("pick_test", "all_test", "all_train", "pick_train"):
            print("   ", g, e[g])
    print(json.dumps(r["half"], ensure_ascii=False))
