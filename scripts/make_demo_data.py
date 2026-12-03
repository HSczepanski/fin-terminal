#!/usr/bin/env python3
"""Write SYNTHETIC data with the same shape as the real pipeline output, into demo/.
For offline UI development and the sandboxed preview only. These numbers are not market data."""
import datetime as dt
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import fetch_data as fd  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "demo"
random.seed(7)
TODAY = dt.date.today()
NOTE = "sample data"


def dates(freq, years):
    d, out = TODAY - dt.timedelta(days=int(365.25 * years)), []
    while d <= TODAY:
        if freq == "D" and d.weekday() < 5:
            out.append(d)
        elif freq == "W" and d.weekday() == 3:
            out.append(d)
        elif freq == "M" and d.day == 1:
            out.append(d)
        elif freq == "Q" and d.day == 1 and d.month in (1, 4, 7, 10):
            out.append(d)
        d += dt.timedelta(days=1)
    return out


LEVEL = {"DFF": 4.0, "SOFR": 4.0, "DGS3MO": 4.0, "DGS2": 3.6, "DGS5": 3.7, "DGS10": 4.1, "DGS30": 4.6, "T10Y2Y": 0.5,
         "T10Y3M": 0.1, "DFII10": 1.8, "T10YIE": 2.3, "MORTGAGE30US": 6.4, "BAMLC0A0CM": 0.85, "BAMLH0A0HYM2": 3.0,
         "NFCI": -0.5, "UNRATE": 4.3, "ICSA": 225, "A191RL1Q225SBEA": 2.0, "VIXCLS": 17, "DTWEXBGS": 121,
         "DCOILWTICO": 62, "WALCL": 6600, "RRPONTSYD": 50, "CPIAUCSL": 310, "CPILFESL": 318, "PCEPILFE": 124,
         "PAYEMS": 159000, "INDPRO": 103, "RSAFS": 720000, "CUSR0000SAH1": 420, "CUSR0000SASLE": 430, "CUSR0000SACL1E": 165,
         "CPIUFDSL": 340, "CPIENGSL": 280, "PPIFIS": 150, "JTSJOL": 7200, "CES0500000003": 36, "HOUST": 1350, "PERMIT": 1400,
         "UMCSENT": 60, "TCU": 77, "SP500": 6500, "NASDAQCOM": 21000, "DEXJPUS": 150, "DEXUSEU": 1.16, "GASREGW": 3.1,
         "WCESTUS1": 430, "IRLTLT01DEM156N": 2.6, "IRLTLT01GBM156N": 4.5, "IRLTLT01JPM156N": 1.6, "IRLTLT01ITM156N": 3.5, "IRLTLT01CAM156N": 3.2}
FREQ = {"MORTGAGE30US": "W", "NFCI": "W", "ICSA": "W", "WALCL": "W", "A191RL1Q225SBEA": "Q", "GASREGW": "W", "WCESTUS1": "W",
        **{k: "M" for k in ("CUSR0000SAH1", "CUSR0000SASLE", "CUSR0000SACL1E", "CPIUFDSL", "CPIENGSL", "PPIFIS", "JTSJOL", "CES0500000003",
                            "HOUST", "PERMIT", "UMCSENT", "TCU", "IRLTLT01DEM156N", "IRLTLT01GBM156N", "IRLTLT01JPM156N", "IRLTLT01ITM156N", "IRLTLT01CAM156N")},
        "UNRATE": "M", "CPIAUCSL": "M", "CPILFESL": "M", "PCEPILFE": "M", "PAYEMS": "M", "INDPRO": "M", "RSAFS": "M"}


def walk(n, end, vol, drift=0.0):
    v, out = end, []
    for _ in range(n):
        out.append(v)
        v -= random.gauss(drift, vol)
    return out[::-1]


def macro():
    series = []
    for sid, name, group, units, kind in config.FRED_SERIES:
        f = FREQ.get(sid, "D")
        ds = dates(f, 12 if f in "MQ" else 6 if f == "W" else 3)
        lvl = LEVEL[sid]
        if kind in ("yoy", "diff"):
            vals = walk(len(ds), lvl, lvl * 0.0015, lvl * 0.0025) if kind == "yoy" else walk(len(ds), lvl, lvl * 0.0004, lvl * 0.0009)
        else:
            vals = walk(len(ds), lvl, max(abs(lvl) * 0.012, 0.02))
        obs = list(zip([d.isoformat() for d in ds], vals))
        obs = fd.transform_series(obs, kind)
        start = fd.history_start(1 if f == "D" else 7 if f == "W" else 30).isoformat()
        obs = [(d, round(v, 3)) for d, v in obs if d >= start]
        series.append({"id": sid, "name": name, "group": group, "units": units, "freq": f, "transform": kind,
                       **fd.summarize(obs), "history": obs})
    return {"source": f"FRED ({NOTE})", "source_url": "https://fred.stlouisfed.org/", "updated": fd.now_iso(), "series": series, "errors": []}


def curve():
    base = [3.98, 3.96, 3.93, 3.9, 3.82, 3.66, 3.52, 3.5, 3.58, 3.74, 4.0, 4.5, 4.6]
    by = {}
    for i, d in enumerate(reversed(dates("D", 2.2))):
        shock = math.sin(i / 60) * 0.35 + random.gauss(0, 0.02)
        by[d.isoformat()] = {t: round(b + shock * (1 - k / 20) + (i / 500) * (0.6 - k / 12), 3) for k, (t, b) in enumerate(zip(config.CURVE_TENORS, base))}
    c = fd.build_curve(by, f"U.S. Treasury ({NOTE})")
    c["source_url"] = "https://home.treasury.gov/"
    return c


def rates():
    d = (TODAY - dt.timedelta(days=1)).isoformat()
    mk = lambda t, r, v: {"effectiveDate": d, "type": t, "percentRate": r, "percentPercentile1": r - 0.05, "percentPercentile25": r - 0.01,
                          "percentPercentile75": r + 0.01, "percentPercentile99": r + 0.07, "volumeInBillions": v}
    effr = mk("EFFR", 3.9, 95); effr.update(targetRateFrom=3.75, targetRateTo=4.0)
    return {"source": f"NY Fed ({NOTE})", "source_url": "https://www.newyorkfed.org/markets/reference-rates", "updated": fd.now_iso(),
            "rates": [mk("SOFR", 3.92, 3100), effr, mk("OBFR", 3.9, 190), mk("TGCR", 3.89, 1250), mk("BGCR", 3.89, 1290),
                      {"effectiveDate": d, "type": "SOFRAI", "average30day": 3.93, "average90day": 3.85, "average180day": 3.77, "index": 1.2678}]}


def auctions():
    terms = [("4-Week", "Bill"), ("8-Week", "Bill"), ("13-Week", "Bill"), ("26-Week", "Bill"), ("2-Year", "Note"), ("5-Year", "Note"),
             ("7-Year", "Note"), ("10-Year", "Note"), ("20-Year", "Bond"), ("30-Year", "Bond"), ("52-Week", "Bill")]
    up, res = [], []
    for i in range(10):
        t, ty = terms[i % len(terms)]
        ad = TODAY + dt.timedelta(days=1 + i)
        up.append({"auction_date": ad.isoformat(), "issue_date": (ad + dt.timedelta(days=3)).isoformat(), "security_term": t, "security_type": ty,
                   "cusip": "DEMO" + str(1000 + i), "offering_amt": random.choice([None, 6.5e10, 8.0e10, 4.4e10]), "reopening": "No"})
    for i in range(20):
        t, ty = terms[i % len(terms)]
        tot = random.choice([4.2e10, 6.9e10, 8.1e10, 1.3e10])
        ind, dr = random.uniform(.55, .75), random.uniform(.12, .22)
        r = {"auction_date": (TODAY - dt.timedelta(days=1 + i)).isoformat(), "security_term": t, "security_type": ty, "cusip": "DEMO" + str(2000 + i),
             "bid_to_cover_ratio": round(random.uniform(2.3, 3.1), 2), "total_accepted": tot, "indirect_bidder_accepted": tot * ind,
             "direct_bidder_accepted": tot * dr, "primary_dealer_accepted": tot * (1 - ind - dr)}
        r["high_investment_rate" if ty == "Bill" else "high_yield"] = round(random.uniform(3.5, 4.7), 3)
        res.append(r)
    return {"source": f"Treasury Fiscal Data ({NOTE})", "source_url": "https://fiscaldata.treasury.gov/", "updated": fd.now_iso(), "upcoming": up, "results": res}


def filings():
    cos = []
    for t, n, rev0 in (("ACME", "Acme Demo Corp", 42e9), ("GLBX", "Globex Demo Inc", 9.5e9), ("INIT", "Initech Demo Holdings", 2.2e9)):
        fy = [(dt.date(TODAY.year - k, 12, 31).isoformat(), rev0 * (0.92 ** k)) for k in range(5, 0, -1)]
        q = [((dt.date(TODAY.year, 1, 1) - dt.timedelta(days=91 * k)).isoformat(), rev0 / 4 * (0.98 ** k)) for k in range(8, 0, -1)]
        fin = {}
        for key, m in (("revenue", 1), ("operating_income", .2), ("net_income", .15), ("cfo", .22), ("capex", .06), ("eps_diluted", None),
                       ("cash", .3), ("total_assets", 2.1), ("lt_debt", .5), ("equity", .9)):
            f = (lambda v: round(v / 1e9 * 0.8, 2)) if m is None else (lambda v, m=m: round(v * m))
            fin[key] = {"annual": [[d, f(v), None, "FY"] for d, v in fy], "quarterly": [[d, f(v), None, "Q"] for d, v in q], "tag": "demo"}
        fl = [{"form": f, "filed": (TODAY - dt.timedelta(days=9 * i + 2)).isoformat(), "period": "", "desc": "Demo filing", "items": "2.02,9.01" if f == "8-K" else "",
               "url": "https://www.sec.gov/edgar/search/"} for i, f in enumerate(["8-K", "10-Q", "8-K", "DEF 14A", "10-K", "8-K"])]
        cos.append({"ticker": t, "name": n, "cik": "0000000000", "sic": "0000", "sic_desc": "Demo industry", "exchange": "DEMO", "fiscal_year_end": "1231",
                    "state_inc": "DE", "filings": fl, "financials": fin, "edgar_url": "https://www.sec.gov/edgar/search/"})
    return {"source": f"SEC EDGAR ({NOTE})", "source_url": "https://www.sec.gov/edgar", "updated": fd.now_iso(), "companies": cos, "errors": []}


def liquidity():
    tga = [[d.isoformat(), round(800 + 150 * math.sin(i / 40) + random.gauss(0, 15), 1)] for i, d in enumerate(dates("D", 3))]
    debt = [[d.isoformat(), round(36 + i * 0.0025, 4), round(29 + i * 0.002, 4)] for i, d in enumerate(dates("D", 3))]
    return {"source": f"Treasury Fiscal Data ({NOTE})", "source_url": "https://fiscaldata.treasury.gov/", "updated": fd.now_iso(), "tga": tga, "debt": debt}


def cot():
    markets = []
    for code, label, rep, group in config.COT_MARKETS:
        oi = random.uniform(2e5, 2e6)
        hist, spec = [], random.gauss(0, oi * .1)
        for d in dates("W", 3):
            if d.weekday() != 3:
                continue
            spec += random.gauss(0, oi * .015)
            dd = (d - dt.timedelta(days=2)).isoformat()
            hist.append([dd, round(spec), round(-spec * .6 + random.gauss(0, oi * .02)), round(-spec * .3), round(oi)])
        rows = [{"report_date_as_yyyy_mm_dd": h[0]} for h in hist]
        m = {"code": code, "label": label, "report": rep, "group": group, "name": f"{label.upper()} (DEMO)", "date": hist[-1][0],
             "spec_net": hist[-1][1], "inst_net": hist[-1][2], "dealer_net": hist[-1][3], "oi": hist[-1][4], "spec_chg": hist[-1][1] - hist[-2][1],
             "spec_pct_oi": round(hist[-1][1] / hist[-1][4] * 100, 1),
             "spec_percentile": round(sum(1 for h in hist if h[1] <= hist[-1][1]) / len(hist) * 100), "history": hist}
        markets.append(m)
    return {"source": f"CFTC COT ({NOTE})", "source_url": "https://www.cftc.gov/", "updated": fd.now_iso(), "markets": markets, "missing": []}


def ecb():
    out = []
    for sid, flow, key, name, group, units in config.ECB_SERIES:
        f = "M" if flow == "ICP" else "D"
        lvl = {"ESTR": 1.93, "ECBDFR": 2.0, "EAGB2Y": 2.0, "EAGB10Y": 2.7, "EAHICP": 2.1, "EURUSDREF": 1.16}[sid]
        ds = dates(f, 6 if f == "M" else 3)
        vals = [lvl] * len(ds) if sid == "ECBDFR" else walk(len(ds), lvl, lvl * 0.006)
        obs = [(d.isoformat(), round(v, 3)) for d, v in zip(ds, vals)]
        out.append({"id": sid, "name": name, "group": group, "units": units, "freq": f, "transform": None, **fd.summarize(obs), "history": obs})
    return {"source": f"ECB Data Portal ({NOTE})", "source_url": "https://data.ecb.europa.eu/", "updated": fd.now_iso(), "series": out, "errors": []}


def fed_news():
    kinds = ["Sample: FOMC statement", "Sample: Speech on the economic outlook", "Sample: Testimony on monetary policy", "Sample: Minutes of the FOMC meeting",
             "Sample: Speech on bank supervision", "Sample: Release of H.4.1 balance sheet data"]
    items = [{"title": kinds[i % len(kinds)] + " (live build shows real Fed releases)", "link": "https://www.federalreserve.gov/newsevents.htm",
              "date": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=i * 2)).isoformat(), "kind": ["Press", "Speech", "Testimony"][i % 3], "category": ""} for i in range(12)]
    return {"source": f"Federal Reserve RSS ({NOTE})", "source_url": "https://www.federalreserve.gov/feeds/feeds.htm", "updated": fd.now_iso(), "items": items, "errors": []}


def econ_calendar():
    names = ["Employment Situation (sample date)", "Consumer Price Index (sample date)", "Unemployment Insurance Weekly Claims Report (sample date)", "H.4.1 Factors Affecting Reserve Balances (sample date)",
             "Gross Domestic Product (sample date)", "Personal Income and Outlays (sample date)", "Regional manufacturing survey (sample date)"]
    rel = [{"date": (TODAY + dt.timedelta(days=1 + i)).isoformat(), "id": 0, "name": n, "major": "Regional" not in n} for i, n in enumerate(names)]
    return {"source": f"FRED release calendar ({NOTE})", "source_url": "https://fred.stlouisfed.org/releases/calendar", "updated": fd.now_iso(), "releases": rel}


CP_DEMO = [("chokepoint6", "Strait of Hormuz", 26.6, 56.4, 38), ("chokepoint5", "Malacca Strait", 2.6, 101.0, 75), ("chokepoint1", "Suez Canal", 30.5, 32.4, 22),
            ("chokepoint4", "Bab el-Mandeb Strait", 12.6, 43.4, 14), ("chokepoint2", "Panama Canal", 9.1, -79.7, 7), ("chokepoint3", "Bosporus Strait", 41.1, 29.05, 15),
            ("chokepoint7", "Cape of Good Hope", -34.6, 18.5, 28), ("chokepoint8", "Gibraltar Strait", 35.95, -5.6, 30), ("chokepoint9", "Dover Strait", 51.0, 1.4, 45),
            ("chokepoint10", "Oresund Strait", 55.9, 12.7, 18), ("chokepoint11", "Taiwan Strait", 24.0, 119.5, 32), ("chokepoint12", "Lombok Strait", -8.7, 115.7, 4),
            ("chokepoint13", "Makassar Strait", -2.0, 118.0, 6), ("chokepoint14", "Sunda Strait", -6.0, 105.8, 5), ("chokepoint15", "Korea Strait", 34.3, 129.3, 30),
            ("chokepoint16", "Yucatan Channel", 21.7, -85.8, 9)]


def portwatch():
    meta, daily = [], []
    for pid, name, lat, lon, base in CP_DEMO:
        meta.append({"portid": pid, "portname": name, "lat": lat, "lon": lon, "fullname": name + " (DEMO)", "industry_top1": "Mineral Fuels (demo)"})
        trend = random.uniform(-0.25, 0.15)
        for back in range(410, -1, -1):
            d = TODAY - dt.timedelta(days=back + 4)
            k = 1 + trend * (1 - back / 410)
            tank = max(0, round(random.gauss(base * k, base * .12)))
            cont = max(0, round(random.gauss(base * .8 * k, base * .1)))
            bulk = max(0, round(random.gauss(base * .6, base * .1)))
            daily.append({"date": d.isoformat(), "portid": pid, "portname": name, "n_tanker": tank, "n_container": cont, "n_dry_bulk": bulk,
                          "n_general_cargo": 3, "n_roro": 1, "n_total": tank + cont + bulk + 4, "capacity_tanker": tank * 95000, "capacity": (tank + cont + bulk) * 70000})
    cps = fd.build_portwatch(meta, daily, 400)
    return {"source": f"IMF PortWatch ({NOTE})", "source_url": "https://portwatch.imf.org/", "citation": "Sample values. Live: Sources: UN Global Platform; IMF PortWatch (portwatch.imf.org).",
            "updated": fd.now_iso(), "chokepoints": cps}


def ships():
    routes = json.loads((Path(__file__).resolve().parent.parent / "data/static/routes.json").read_text())["routes"]
    tankers, cargo = [], []
    for r in routes:
        n = 120 if r["commodity"] in ("crude", "lng") else 90
        for _ in range(n):
            i = random.randrange(len(r["path"]) - 1)
            a, b = r["path"][i], r["path"][i + 1]
            if abs(a[0] - b[0]) > 180:
                continue
            t = random.random()
            lon, lat = a[0] + (b[0] - a[0]) * t + random.gauss(0, .35), a[1] + (b[1] - a[1]) * t + random.gauss(0, .35)
            if r["commodity"] in ("crude", "lng"):
                tankers.append([round(lon, 3), round(lat, 3), round(random.uniform(9, 14), 1), random.randrange(360), f"DEMO{len(tankers)}",
                                f"Sample TANKER {len(tankers)}", random.choice(["NINGBO", "SIKKA", "ROTTERDAM", "ULSAN", "FOR ORDERS"]), round(random.uniform(9, 21), 1), random.choice([183, 250, 274, 333]), fd.now_iso()])
            else:
                cargo.append([round(lon, 3), round(lat, 3), round(random.uniform(10, 18), 1), random.randrange(360)])
    return {"source": f"AISStream.io ({NOTE})", "source_url": "https://aisstream.io/", "updated": fd.now_iso(), "window_seconds": 150,
            "tankers": tankers, "cargo": cargo, "positions_seen": len(tankers) + len(cargo) + 4000, "typed": len(tankers) + len(cargo)}


def ownership():
    mgrs = ["Sample Index Advisors", "Sample Global Investors", "Sample Street Partners", "Sample Capital Research", "Sample Pension Fund",
            "Sample Quant Strategies", "Sample Growth Fund", "Sample Value Partners", "Sample Insurance Co", "Sample Wealth Mgmt",
            "Sample Sovereign Fund", "Sample Hedge LP", "Sample Bank Trust", "Sample Endowment", "Sample Family Office"]
    out = {}
    for t, n, so in (("ACME", "Acme Demo Corp", 2.1e9), ("GLBX", "Globex Demo Inc", 6.0e8), ("INIT", "Initech Demo Holdings", 1.5e8)):
        top = []
        for i, m in enumerate(mgrs):
            sh = so * (0.085 / (i + 1) ** 0.9)
            chg = sh * random.uniform(-0.12, 0.15)
            status = "new" if i == 13 else ""
            top.append([m, str(1000 + i), round(sh), round(sh * 120), round(sh / so * 100, 3), round(chg if not status else sh), status])
        inst = {"period": "2026-09-30", "prev_period": "2026-06-30", "cusip": "DEMO00000", "holders": 2140, "prev_holders": 2098,
                "total_shares": round(so * .68), "total_value": round(so * .68 * 120), "inst_pct_out": 68.0, "new_positions": 151, "exited": 109,
                "top": top, "buyers": sorted([r for r in top if r[5] > 0], key=lambda r: -r[5])[:8],
                "sellers": sorted([r for r in top if r[5] < 0], key=lambda r: r[5])[:8] + [["Sample Closed Fund", "9", 0, 0, 0, -round(so * .004), "exited"]]}
        rows = []
        for k in range(14):
            code = random.choice(["S", "S", "M", "F", "A", "P"])
            rows.append({"owner": random.choice(["Sample Jane Doe", "Sample John Roe", "Sample Alex Poe"]), "role": random.choice(["CEO", "CFO", "Director"]),
                         "date": (TODAY - dt.timedelta(days=4 + k * 9)).isoformat(), "code": code, "shares": round(random.uniform(1e3, 5e4)),
                         "price": round(random.uniform(90, 140), 2), "ad": "D" if code in "SF" else "A", "after": round(random.uniform(1e5, 9e5)),
                         "direct": "D", "url": "https://www.sec.gov/edgar/search/"})
        val = lambda x: x["shares"] * x["price"]  # noqa: E731
        summ = {"days": 90, "buy_value": round(sum(val(x) for x in rows if x["code"] == "P" and x["date"] >= (TODAY - dt.timedelta(days=90)).isoformat())),
                "sell_value": round(sum(val(x) for x in rows if x["code"] == "S" and x["date"] >= (TODAY - dt.timedelta(days=90)).isoformat())), "buyers": 1, "sellers": 2}
        out[t] = {"name": n, "cik": "0000000000", "shares_out": so, "inst": inst, "insiders": {"summary": summ, "rows": rows},
                  "beneficial": [{"form": "SC 13G/A", "filed": (TODAY - dt.timedelta(days=40 * k + 20)).isoformat(), "holder": mgrs[k], "url": "https://www.sec.gov/edgar/search/"} for k in range(4)],
                  "gleif": {"lei": "DEMO0000000000000000", "legal_name": n.upper(), "jurisdiction": "US-DE", "status": "ISSUED", "ultimate_parent": None,
                            "children": {"total": 214, "by_country": [["US", 88], ["GB", 21], ["DE", 17], ["IE", 12], ["JP", 11], ["CN", 9], ["NL", 8], ["SG", 7]], "sample": []},
                            "url": "https://search.gleif.org/"},
                  "ex21": {"filed": "2026-02-20", "url": "https://www.sec.gov/edgar/search/", "count": 96,
                           "by_jurisdiction": [["Delaware", 41], ["United Kingdom", 9], ["Ireland", 8], ["Germany", 7], ["Japan", 5]],
                           "rows": [[f"{n.split()[0]} Demo Subsidiary {i} LLC", random.choice(["Delaware", "Ireland", "Germany"])] for i in range(1, 25)]}}
    return {"source": f"SEC EDGAR + GLEIF ({NOTE})", "source_url": "https://www.sec.gov/dera/data/form-13f", "updated": fd.now_iso(), "companies": out, "errors": []}


def splc():
    mk = lambda n, pct, basis="revenue", anon=False, tk=None: {"name": n, "rel": "customer", "basis": basis, "pct": pct, "start": "2025-01-01", "end": "2025-12-31", "anonymized": anon, "ticker": tk}  # noqa: E731
    comp = {
        "ACME": {"name": "Acme Demo Corp", "customers": [mk("Globex Demo Inc", 18.0, tk="GLBX"), mk("Sample Retail Co", 12.5), mk("Customer A", 11.0, anon=True)],
                 "suppliers": [{**mk("Supplier A", 34.0, "purchases", True), "rel": "supplier"}],
                 "reverse": [{"supplier": "Initech Demo Holdings", "ticker": "INIT", "cik": "0", "pct": 27.0, "basis": "revenue", "end": "2025-12-31", "label": "Acme Demo Corp", "filed": "2026-02-10", "url": "https://www.sec.gov/edgar/search/"},
                             {"supplier": "Sample Components Ltd", "ticker": None, "cik": "0", "pct": 14.0, "basis": "revenue", "end": "2025-09-30", "label": "Acme", "filed": "2025-11-20", "url": "https://www.sec.gov/edgar/search/"},
                             {"supplier": "Sample Logistics Inc", "ticker": None, "cik": "0", "pct": 10.5, "basis": "receivables", "end": "2025-12-31", "label": "Acme Demo Corp", "filed": "2026-03-01", "url": "https://www.sec.gov/edgar/search/"}],
                 "filing": {"acc": "demo", "filed": "2026-02-20", "url": "https://www.sec.gov/edgar/search/"}, "candidates_checked": 20},
        "GLBX": {"name": "Globex Demo Inc", "customers": [mk("Customer A", 22.0, anon=True), mk("Customer B", 10.0, anon=True)], "suppliers": [],
                 "reverse": [{"supplier": "Acme Demo Corp", "ticker": "ACME", "cik": "0", "pct": 18.0, "basis": "revenue", "end": "2025-12-31", "label": "Globex Demo Inc", "filed": "2026-02-20", "url": "https://www.sec.gov/edgar/search/"}],
                 "filing": {"acc": "demo", "filed": "2026-03-01", "url": "https://www.sec.gov/edgar/search/"}, "candidates_checked": 20},
        "INIT": {"name": "Initech Demo Holdings", "customers": [mk("Acme Demo Corp", 27.0, tk="ACME")], "suppliers": [], "reverse": [],
                 "filing": {"acc": "demo", "filed": "2026-02-10", "url": "https://www.sec.gov/edgar/search/"}, "candidates_checked": 20},
    }
    return {"source": f"SEC EDGAR XBRL ({NOTE})", "source_url": "https://www.sec.gov/edgar/search/", "updated": fd.now_iso(), "built": TODAY.isoformat(), "companies": comp, "errors": []}


def main():
    OUT.mkdir(exist_ok=True)
    fomc = {"source": "Federal Reserve Board, FOMC calendar", "source_url": "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
            "updated": fd.now_iso(), "meetings": [{"start": s, "end": e, "sep": p} for s, e, p in config.FOMC_MEETINGS],
            "note": "Dates are tentative until confirmed at the preceding meeting."}
    files = {"macro": macro(), "yield_curve": curve(), "rates": rates(), "auctions": auctions(), "filings": filings(), "fomc": fomc,
             "liquidity": liquidity(), "cot": cot(), "ecb": ecb(), "fed_news": fed_news(), "econ_calendar": econ_calendar(),
             "portwatch": portwatch(), "ships": ships(), "ownership": ownership(), "splc": splc()}
    files["meta"] = {"updated": fd.now_iso(), "demo": True, "sources": {k: {"ok": True, "at": fd.now_iso(), "msg": NOTE} for k in ("fred", "curve", "auctions", "rates", "fomc", "edgar", "liquidity", "cot", "ecb", "fednews", "fredcal", "imports", "portwatch", "ships", "ownership", "splc")}}
    for k, v in files.items():
        (OUT / f"{k}.json").write_text(json.dumps(v, separators=(",", ":")))
    print("wrote", ", ".join(files))


if __name__ == "__main__":
    main()
