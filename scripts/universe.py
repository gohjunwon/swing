"""미국 상장 보통주 전체 목록 (나스닥 공식 종목 파일)"""
import re
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))
import lib as L  # noqa: E402

BAD = re.compile(r"warrant|\bunits?\b|\bright|preferred|depositary shares? representing|notes due|debenture|"
                 r"% |trust preferred|acquisition corp|blank check|\bsubordinated|\bbond", re.I)


def us_stocks():
    out = {}
    txt = L.get("https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt").decode("utf-8", "ignore")
    for line in txt.splitlines()[1:]:
        p = line.split("|")
        if len(p) < 8 or p[0].startswith("File Creation"):
            continue
        sym, name, test, etf = p[0], p[1], p[3], p[6]
        if test == "Y" or etf == "Y" or BAD.search(name) or not re.fullmatch(r"[A-Z]{1,5}", sym):
            continue
        out[sym] = {"n": name.split(" - ")[0].strip(), "x": "NASDAQ"}
    txt = L.get("https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt").decode("utf-8", "ignore")
    exch = {"A": "NYSE American", "N": "NYSE", "P": "NYSE Arca", "Z": "Cboe", "V": "IEX"}
    for line in txt.splitlines()[1:]:
        p = line.split("|")
        if len(p) < 8 or p[0].startswith("File Creation"):
            continue
        sym, name, ex, etf, test = p[0], p[1], p[2], p[4], p[6]
        if test == "Y" or etf == "Y" or BAD.search(name) or ex not in ("A", "N"):
            continue
        if not re.fullmatch(r"[A-Z]{1,5}(\.[A-B])?", sym):
            continue
        out[sym] = {"n": name.split(" Common Stock")[0].split(" - ")[0].strip(), "x": exch.get(ex, ex)}
    return out
