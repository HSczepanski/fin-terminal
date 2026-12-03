#!/usr/bin/env python3
"""Pull free, primary-source market data into data/*.json for the terminal front end.

Sources (all free, no keys required):
  FRED (St. Louis Fed)       fredgraph.csv endpoint          -> data/macro.json
  U.S. Treasury              daily par yield curve CSV       -> data/yield_curve.json
  Treasury Fiscal Data API   upcoming auctions + results     -> data/auctions.json
  NY Fed Markets API         SOFR/EFFR/OBFR/TGCR/BGCR        -> data/rates.json
  Federal Reserve            FOMC calendar (config.py)       -> data/fomc.json
  SEC EDGAR                  submissions + companyfacts      -> data/filings.json
  Treasury Fiscal Data       TGA cash + Debt to the Penny    -> data/liquidity.json
  CFTC                       Commitments of Traders          -> data/cot.json
  ECB Data Portal            ESTR, DFR, euro govt curve, HICP -> data/ecb.json
  Federal Reserve            press/speech RSS                -> data/fed_news.json
  FRED API (optional key)    release calendar                -> data/econ_calendar.json
  Investing.com              CSVs you drop in data/imports/  -> data/imports.json
  IMF PortWatch              chokepoint transits by type     -> data/portwatch.json
  AISStream (optional key)   live tanker/cargo AIS snapshot  -> data/ships.json
  SEC 13F/4/13D-G/Ex-21+GLEIF ownership for the watchlist     -> data/ownership.json
  SEC XBRL + full-text search supply-chain links (weekly)     -> data/splc.json

Each source is independent: if one fails, its previous file is kept and the error is
recorded in data/meta.json so the front end can show it.

Usage:  SEC_USER_AGENT="Your Name you@example.com" python scripts/fetch_data.py [--only fred,curve,...]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TODAY = dt.date.today()

DEFAULT_UA = "FinTerminal/0.1 (open-source; set SEC_USER_AGENT)"


# ---------------------------------------------------------------- HTTP
def http_get(url: str, *, ua: str | None = None, retries: int = 3, timeout: int = 30) -> bytes:
    headers = {"User-Agent": ua or DEFAULT_UA, "Accept-Encoding": "identity"}
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 403, 404):
                break  # not retryable
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


def write_json(name: str, obj) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = DATA / f".{name}.tmp"
    tmp.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    tmp.replace(DATA / name)


def fnum(x):
    """Parse a numeric string; return None for blanks, '.', 'null', 'N/A'."""
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().replace(",", "").replace("$", "").replace("%", "")
    if s in ("", ".", "null", "None", "N/A", "NA"):
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return None if v != v or v in (float("inf"), float("-inf")) else v  # drop NaN / inf


# ---------------------------------------------------------------- FRED
def parse_fred_csv(text: str) -> list[tuple[str, float]]:
    """fredgraph.csv -> [(YYYY-MM-DD, value)], skipping missing values.
    Header is 'observation_date,<ID>' (current) or 'DATE,<ID>' (older)."""
    rows = list(csv.reader(io.StringIO(text)))
    out = []
    for r in rows[1:]:
        if len(r) < 2:
            continue
        v = fnum(r[1])
        if v is not None:
            out.append((r[0][:10], v))
    return out


def transform_series(obs, kind):
    if kind is None:
        return obs
    if kind == "diff":
        return [(d, round(v - obs[i - 1][1], 4)) for i, (d, v) in enumerate(obs) if i > 0]
    if kind == "yoy":
        by_month = {d[:7]: v for d, v in obs}
        out = []
        for d, v in obs:
            y, m = int(d[:4]), d[5:7]
            prev = by_month.get(f"{y - 1}-{m}")
            if prev:
                out.append((d, round((v / prev - 1) * 100, 3)))
        return out
    raise ValueError(kind)


def history_start(freq_days: float) -> dt.date:
    # daily ~3y, weekly ~6y, monthly/quarterly ~11y (extra year feeds YoY)
    years = 3 if freq_days < 5 else 6 if freq_days < 20 else 11
    return TODAY.replace(year=TODAY.year - years)


def fred_download(sid: str, start: dt.date) -> list[tuple[str, float]]:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start.isoformat()}"
    return parse_fred_csv(http_get(url).decode("utf-8", "replace"))


def summarize(obs):
    if not obs:
        return {}
    last_d, last_v = obs[-1]
    prev = obs[-2][1] if len(obs) > 1 else None

    def back(days):
        target = (dt.date.fromisoformat(last_d) - dt.timedelta(days=days)).isoformat()
        cand = [v for d, v in obs if d <= target]
        return cand[-1] if cand else None

    return {"last": last_v, "last_date": last_d, "prev": prev,
            "chg_1m": None if back(30) is None else round(last_v - back(30), 4),
            "chg_1y": None if back(365) is None else round(last_v - back(365), 4)}


def run_fred():
    series, errors = [], []
    for sid, name, group, units, kind in config.FRED_SERIES:
        try:
            raw = fred_download(sid, TODAY.replace(year=TODAY.year - 11))
            if len(raw) > 2:
                gaps = [(dt.date.fromisoformat(raw[i][0]) - dt.date.fromisoformat(raw[i - 1][0])).days
                        for i in range(max(1, len(raw) - 20), len(raw))]
                freq = sorted(gaps)[len(gaps) // 2]
            else:
                freq = 30
            scale = config.FRED_SCALE.get(sid)
            if scale:
                raw = [(d, v * scale) for d, v in raw]
            obs = transform_series(raw, kind)
            start = history_start(freq).isoformat()
            obs = [(d, round(v, 4)) for d, v in obs if d >= start]
            series.append({"id": sid, "name": name, "group": group, "units": units,
                           "freq": "D" if freq < 5 else "W" if freq < 20 else "M" if freq < 60 else "Q",
                           "transform": kind, **summarize(obs), "history": obs})
        except Exception as e:  # noqa: BLE001
            errors.append(f"{sid}: {e}")
        time.sleep(0.3)
    if not series:
        raise RuntimeError("; ".join(errors) or "no FRED series downloaded")
    write_json("macro.json", {"source": "FRED, Federal Reserve Bank of St. Louis",
                              "source_url": "https://fred.stlouisfed.org/",
                              "updated": now_iso(), "series": series, "errors": errors})
    return f"{len(series)} series" + (f", {len(errors)} failed" if errors else "")


# ---------------------------------------------------------------- Treasury yield curve
def treasury_curve_url(year: int) -> str:
    return ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            f"daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
            f"&field_tdr_date_value={year}&page&_format=csv")


def parse_treasury_csv(text: str) -> dict[str, dict[str, float]]:
    """-> {YYYY-MM-DD: {tenor: yield}}; Treasury dates are MM/DD/YYYY."""
    out = {}
    for row in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        raw = row.get("Date") or ""
        try:
            d = dt.datetime.strptime(raw.strip(), "%m/%d/%Y").date().isoformat()
        except ValueError:
            continue
        vals = {k.strip(): fnum(v) for k, v in row.items() if k and k != "Date"}
        out[d] = {k: v for k, v in vals.items() if v is not None}
    return out


def pick_on_or_before(by_date: dict, target: dt.date):
    keys = sorted(k for k in by_date if k <= target.isoformat())
    return (keys[-1], by_date[keys[-1]]) if keys else (None, None)


def build_curve(by_date: dict, source: str):
    if not by_date:
        raise RuntimeError("no curve rows")
    latest = max(by_date)
    ld = dt.date.fromisoformat(latest)
    snaps = []
    for label, days in (("Latest", 0), ("1W ago", 7), ("1M ago", 30), ("1Y ago", 365)):
        d, row = pick_on_or_before(by_date, ld - dt.timedelta(days=days))
        if row:
            snaps.append({"label": label, "date": d,
                          "points": [[t, row[t]] for t in config.CURVE_TENORS if t in row]})
    # 2s10s and 3m10y history (last 2y) for the spread chart
    hist = []
    for d in sorted(by_date):
        r = by_date[d]
        if d >= (ld - dt.timedelta(days=730)).isoformat() and "10 Yr" in r and "2 Yr" in r:
            hist.append([d, round(r["10 Yr"] - r["2 Yr"], 3),
                         round(r["10 Yr"] - r["3 Mo"], 3) if "3 Mo" in r else None])
    return {"source": source, "updated": now_iso(), "as_of": latest,
            "tenors": config.CURVE_TENORS, "snapshots": snaps, "spread_history": hist}


def run_curve():
    by_date = {}
    try:
        for year in (TODAY.year, TODAY.year - 1, TODAY.year - 2):
            try:
                by_date.update(parse_treasury_csv(http_get(treasury_curve_url(year)).decode("utf-8", "replace")))
            except Exception as e:  # noqa: BLE001
                if year == TODAY.year:
                    raise  # no current-year file -> use the FRED fallback
                print(f"  treasury.gov {year} file unavailable ({e}); continuing", file=sys.stderr)
        if not by_date:
            raise RuntimeError("no rows in Treasury CSV")
        src = "U.S. Department of the Treasury, Daily Par Yield Curve Rates"
    except Exception as e:  # noqa: BLE001
        print(f"  treasury.gov failed ({e}); falling back to FRED", file=sys.stderr)
        by_date = {}
        start = TODAY.replace(year=TODAY.year - 3)
        for tenor, sid in config.CURVE_FRED_FALLBACK.items():
            for d, v in fred_download(sid, start):
                by_date.setdefault(d, {})[tenor] = v
            time.sleep(0.3)
        src = "FRED (Treasury constant-maturity series) - fallback"
    write_json("yield_curve.json", build_curve(by_date, src))
    return f"as of {max(by_date)}"


# ---------------------------------------------------------------- Treasury auctions
FISCAL = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service"


def fiscal_get(endpoint: str, params: dict) -> list[dict]:
    q = urllib.parse.urlencode(params, safe=":,[]-")
    return json.loads(http_get(f"{FISCAL}{endpoint}?{q}"))["data"]


def fiscal_get_all(endpoint: str, params: dict, max_pages: int = 10) -> list[dict]:
    """Follow Fiscal Data pagination using meta['total-pages'] (asking past the last page returns 404)."""
    out, page, total = [], 1, 1
    while page <= min(total, max_pages):
        q = urllib.parse.urlencode({**params, "page[number]": str(page)}, safe=":,[]-")
        res = json.loads(http_get(f"{FISCAL}{endpoint}?{q}"))
        out += res.get("data", [])
        total = int((res.get("meta") or {}).get("total-pages") or 1)
        page += 1
    return out


def clean_auction(r: dict) -> dict:
    keep = ["record_date", "auction_date", "issue_date", "announcemt_date", "security_type", "security_term", "cusip",
            "reopening", "offering_amt", "high_yield", "high_discnt_rate", "high_investment_rate", "int_rate",
            "bid_to_cover_ratio", "total_accepted", "primary_dealer_accepted", "direct_bidder_accepted",
            "indirect_bidder_accepted", "maturity_date"]
    # tolerate alternate column names seen in some Fiscal Data versions
    for alt, canon in (("total_accepted_amt", "total_accepted"), ("security_desc", "security_term")):
        if r.get(canon) in (None, "null", "") and r.get(alt) not in (None, "null", ""):
            r = {**r, canon: r[alt]}
    out = {}
    for k in keep:
        v = r.get(k)
        if v in (None, "null", ""):
            continue
        n = fnum(v) if k not in ("cusip", "security_term", "security_type", "reopening") and "date" not in k else None
        out[k] = n if n is not None else v
    return out


def run_auctions():
    # Upcoming: Treasury's announcement dataset, newest publication first. Keep auctions from today on;
    # if every announced auction has already happened, show the latest announced batch instead.
    ann = [clean_auction(r) for r in fiscal_get("/v1/accounting/od/upcoming_auctions", {"sort": "-record_date", "page[size]": "100"})]
    upcoming = sorted([r for r in ann if r.get("auction_date", "") >= TODAY.isoformat()], key=lambda r: r["auction_date"])
    upcoming_note = None
    if not upcoming and ann:
        last_rec = max((r.get("record_date") or "") for r in ann) if any(r.get("record_date") for r in ann) else None
        upcoming = sorted(ann, key=lambda r: r.get("auction_date", ""))[-12:]
        upcoming_note = f"No auctions announced beyond today yet; showing the latest announced (published {last_rec or 'recently'})."
    # Results: newest auctions that have results (bid-to-cover); announced-but-not-held rows are skipped.
    results = [clean_auction(r) for r in fiscal_get("/v1/accounting/od/auctions_query",
                                                    {"filter": f"auction_date:lte:{TODAY.isoformat()}", "sort": "-auction_date", "page[size]": "120"})]
    results = [r for r in results if "bid_to_cover_ratio" in r][:40]
    write_json("auctions.json", {"source": "U.S. Treasury Fiscal Data API",
                                 "source_url": "https://fiscaldata.treasury.gov/datasets/treasury-securities-auctions-data/",
                                 "updated": now_iso(),
                                 "upcoming": upcoming, "upcoming_note": upcoming_note,
                                 "latest_result": results[0]["auction_date"] if results else None,
                                 "results": results})
    return f"{len(upcoming)} upcoming, {len(results)} results"


# ---------------------------------------------------------------- NY Fed reference rates
def run_rates():
    data = json.loads(http_get("https://markets.newyorkfed.org/api/rates/all/latest.json"))
    rates = []
    for r in data.get("refRates", []):
        rates.append({k: r[k] for k in ("effectiveDate", "type", "percentRate", "percentPercentile1",
                                        "percentPercentile25", "percentPercentile75", "percentPercentile99",
                                        "volumeInBillions", "targetRateFrom", "targetRateTo",
                                        "average30day", "average90day", "average180day", "index") if k in r})
    write_json("rates.json", {"source": "Federal Reserve Bank of New York, Markets Data API",
                              "source_url": "https://www.newyorkfed.org/markets/reference-rates",
                              "updated": now_iso(), "rates": rates})
    return f"{len(rates)} rates"


# ---------------------------------------------------------------- FOMC
def run_fomc():
    meetings = [{"start": s, "end": e, "sep": sep} for s, e, sep in config.FOMC_MEETINGS]
    write_json("fomc.json", {"source": "Federal Reserve Board, FOMC calendar",
                             "source_url": "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
                             "updated": now_iso(), "meetings": meetings,
                             "note": "Dates are tentative until confirmed at the preceding meeting."})
    return f"{len(meetings)} meetings"


# ---------------------------------------------------------------- SEC EDGAR
def sec_ua() -> str:
    ua = os.environ.get("SEC_USER_AGENT", "").strip()
    if "@" not in ua:
        raise RuntimeError("SEC requires a contact User-Agent: set SEC_USER_AGENT='Name email@domain'")
    return ua


def pick_facts(facts: dict, tags: list[str], balance: bool):
    """Return (annual, quarterly) lists of {end, val, fy, fp, form, filed, tag}. Tags are merged period by period
    (earlier tags in the list win), so a company that switches tags (e.g. Revenues -> RevenueFromContract...) keeps
    a continuous history including its newest year."""
    gaap = facts.get("facts", {}).get("us-gaap", {})
    annual, quarterly = {}, {}
    for pri, tag in enumerate(tags):
        node = gaap.get(tag)
        if not node:
            continue
        units = node.get("units", {})
        unit = "USD" if "USD" in units else ("USD/shares" if "USD/shares" in units else next(iter(units), None))
        if not unit:
            continue
        a_t, q_t = {}, {}
        for f in units[unit]:
            form = f.get("form", "")
            if not form.startswith(("10-K", "10-Q", "20-F", "40-F")):
                continue
            end = f.get("end")
            start = f.get("start")
            rec = {"end": end, "val": f.get("val"), "fy": f.get("fy"), "fp": f.get("fp"),
                   "form": form, "filed": f.get("filed"), "tag": tag, "unit": unit, "pri": pri}
            if balance:
                bucket = a_t if f.get("fp") == "FY" else q_t
            else:
                if not start:
                    continue
                days = (dt.date.fromisoformat(end) - dt.date.fromisoformat(start)).days
                bucket = a_t if 350 <= days <= 380 else q_t if 80 <= days <= 100 else None
                if bucket is None:
                    continue
            # keep the most recently filed value for each period end (captures restatements)
            if end not in bucket or (rec["filed"] or "") > (bucket[end]["filed"] or ""):
                bucket[end] = rec
        for src_b, dst in ((a_t, annual), (q_t, quarterly)):
            for end, rec in src_b.items():
                if end not in dst:  # earlier (preferred) tags already claimed this period
                    dst[end] = rec
    a = sorted(annual.values(), key=lambda r: r["end"])[-5:]
    q = sorted(quarterly.values(), key=lambda r: r["end"])[-8:]
    return a, q


def run_edgar():
    ua = sec_ua()
    tickers = json.loads(http_get("https://www.sec.gov/files/company_tickers.json", ua=ua))
    by_ticker = {v["ticker"].upper(): v for v in tickers.values()}
    companies, errors = [], []
    for t in config.WATCHLIST:
        try:
            info = by_ticker.get(t.upper())
            if not info:
                raise RuntimeError("ticker not in SEC list")
            cik = f"{int(info['cik_str']):010d}"
            time.sleep(0.15)
            sub = json.loads(http_get(f"https://data.sec.gov/submissions/CIK{cik}.json", ua=ua))
            rec = sub.get("filings", {}).get("recent", {})
            filings = []
            for i, form in enumerate(rec.get("form", [])):
                if form not in ("10-K", "10-Q", "8-K", "10-K/A", "10-Q/A", "DEF 14A", "S-1", "20-F", "6-K", "SC 13D", "SC 13G"):
                    continue
                acc = rec["accessionNumber"][i]
                doc = rec["primaryDocument"][i]
                filings.append({"form": form, "filed": rec["filingDate"][i], "period": rec.get("reportDate", [""])[i],
                                "desc": (rec.get("primaryDocDescription") or [""] * (i + 1))[i],
                                "items": (rec.get("items") or [""] * (i + 1))[i],
                                "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"})
                if len(filings) >= 25:
                    break
            time.sleep(0.15)
            facts = json.loads(http_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", ua=ua, timeout=60))
            fin = {}
            for key, tags in config.XBRL_CONCEPTS.items():
                a, q = pick_facts(facts, tags, key in config.BALANCE_ITEMS)
                fin[key] = {"annual": [[r["end"], r["val"], r["fy"], r["fp"]] for r in a],
                            "quarterly": [[r["end"], r["val"], r["fy"], r["fp"]] for r in q],
                            "tag": (a or q)[-1]["tag"] if (a or q) else None}
            so = None
            dei = facts.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
            if dei:
                last_end = max(x["end"] for x in dei)
                so = sum({x.get("accn", i): x["val"] for i, x in enumerate(dei) if x["end"] == last_end}.values())
            companies.append({"ticker": t.upper(), "name": sub.get("name") or info.get("title"), "cik": cik, "shares_out": so,
                              "sic": sub.get("sic"), "sic_desc": sub.get("sicDescription"),
                              "exchange": (sub.get("exchanges") or [None])[0],
                              "fiscal_year_end": sub.get("fiscalYearEnd"),
                              "state_inc": sub.get("stateOfIncorporation"),
                              "filings": filings, "financials": fin,
                              "edgar_url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=&dateb=&owner=include&count=40"})
        except Exception as e:  # noqa: BLE001
            errors.append(f"{t}: {e}")
    if not companies:
        raise RuntimeError("; ".join(errors))
    write_json("filings.json", {"source": "SEC EDGAR (submissions + XBRL companyfacts)",
                                "source_url": "https://www.sec.gov/edgar/sec-api-documentation",
                                "updated": now_iso(), "companies": companies, "errors": errors})
    return f"{len(companies)} companies" + (f", {len(errors)} failed" if errors else "")



# ---------------------------------------------------------------- Treasury liquidity (TGA cash + debt)
def parse_tga(rows: list[dict]) -> list[list]:
    """DTS operating cash balance rows -> [[date, $bn]] for the TGA closing balance.
    Since 2022-04-18 close_today_bal is null; the closing balance sits on the 'TGA Closing Balance'
    row in open_today_bal (per Fiscal Data's table notes)."""
    out = {}
    for r in rows:
        acct = (r.get("account_type") or "").lower()
        if "closing balance" not in acct:
            continue
        v = fnum(r.get("close_today_bal"))
        if v is None:
            v = fnum(r.get("open_today_bal"))
        if v is not None:
            out[r["record_date"]] = round(v / 1000, 1)  # $ millions -> $ billions
    return [[d, out[d]] for d in sorted(out)]


def run_liquidity():
    start = TODAY.replace(year=TODAY.year - 3).isoformat()
    tga_rows = fiscal_get_all("/v1/accounting/dts/operating_cash_balance",
                              {"filter": f"record_date:gte:{start}", "sort": "-record_date", "page[size]": "1000"})
    tga = parse_tga(tga_rows)
    debt_rows = fiscal_get("/v2/accounting/od/debt_to_penny",
                           {"filter": f"record_date:gte:{start}", "sort": "-record_date", "page[size]": "1000",
                            "fields": "record_date,tot_pub_debt_out_amt,debt_held_public_amt,intragov_hold_amt"})
    debt = sorted([[r["record_date"], round(fnum(r["tot_pub_debt_out_amt"]) / 1e12, 4),
                    round(fnum(r["debt_held_public_amt"]) / 1e12, 4)] for r in debt_rows
                   if fnum(r.get("tot_pub_debt_out_amt")) is not None])
    if not tga and not debt:
        raise RuntimeError("no TGA or debt rows returned")
    write_json("liquidity.json", {"source": "U.S. Treasury Fiscal Data (Daily Treasury Statement, Debt to the Penny)",
                                  "source_url": "https://fiscaldata.treasury.gov/datasets/daily-treasury-statement/",
                                  "updated": now_iso(), "tga": tga, "debt": debt})
    return f"TGA {len(tga)} days, debt {len(debt)} days"


# ---------------------------------------------------------------- CFTC Commitments of Traders
def cot_net(row: dict, report: str) -> dict:
    g = lambda k: fnum(row.get(k)) or 0.0  # noqa: E731
    if report == "tff":
        return {"spec": g("lev_money_positions_long") - g("lev_money_positions_short"),
                "inst": g("asset_mgr_positions_long") - g("asset_mgr_positions_short"),
                "dealer": g("dealer_positions_long_all") - g("dealer_positions_short_all"),
                "oi": g("open_interest_all")}
    return {"spec": g("m_money_positions_long_all") - g("m_money_positions_short_all"),
            "inst": g("prod_merc_positions_long") - g("prod_merc_positions_short"),
            "dealer": g("swap_positions_long_all") - g("swap__positions_short_all"),
            "oi": g("open_interest_all")}


def build_cot_market(code, label, report, group, rows):
    rows = sorted(rows, key=lambda r: r["report_date_as_yyyy_mm_dd"])
    hist = []
    for r in rows:
        n = cot_net(r, report)
        hist.append([r["report_date_as_yyyy_mm_dd"][:10], round(n["spec"]), round(n["inst"]), round(n["dealer"]), round(n["oi"])])
    if not hist:
        return None
    specs = [h[1] for h in hist]
    last = hist[-1]
    pct = round(sum(1 for x in specs if x <= last[1]) / len(specs) * 100)
    return {"code": code, "label": label, "report": report, "group": group,
            "name": rows[-1].get("market_and_exchange_names"), "date": last[0],
            "spec_net": last[1], "inst_net": last[2], "dealer_net": last[3], "oi": last[4],
            "spec_chg": last[1] - hist[-2][1] if len(hist) > 1 else None,
            "spec_pct_oi": round(last[1] / last[4] * 100, 1) if last[4] else None,
            "spec_percentile": pct, "history": hist}


def run_cot():
    start = TODAY.replace(year=TODAY.year - config.COT_YEARS).isoformat()
    markets, missing = [], []
    for report, ds in config.COT_DATASETS.items():
        wanted = [m for m in config.COT_MARKETS if m[2] == report]
        codes = ",".join(f"'{m[0]}'" for m in wanted)
        q = urllib.parse.urlencode({
            "$where": f"cftc_contract_market_code in({codes}) AND report_date_as_yyyy_mm_dd >= '{start}T00:00:00'",
            "$order": "report_date_as_yyyy_mm_dd ASC", "$limit": "50000"})
        rows = json.loads(http_get(f"https://publicreporting.cftc.gov/resource/{ds}.json?{q}"))
        by_code = {}
        for r in rows:
            by_code.setdefault(r.get("cftc_contract_market_code"), []).append(r)
        for code, label, rep, group in wanted:
            m = build_cot_market(code, label, rep, group, by_code.get(code, []))
            (markets.append(m) if m else missing.append(f"{label} ({code})"))
        time.sleep(0.5)
    if not markets:
        raise RuntimeError("no COT rows returned")
    write_json("cot.json", {"source": "CFTC Commitments of Traders (TFF + Disaggregated, futures only)",
                            "source_url": "https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm",
                            "updated": now_iso(), "markets": markets, "missing": missing})
    return f"{len(markets)} markets" + (f", {len(missing)} codes missing" if missing else "")


# ---------------------------------------------------------------- ECB Data Portal
def parse_ecb_csv(text: str) -> list[tuple[str, float]]:
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        d, v = (row.get("TIME_PERIOD") or "").strip(), fnum(row.get("OBS_VALUE"))
        if not d or v is None:
            continue
        if len(d) == 7:          # monthly "YYYY-MM"
            d += "-01"
        elif len(d) == 4:        # annual
            d += "-01-01"
        out.append((d[:10], v))
    return sorted(out)


def run_ecb():
    series, errors = [], []
    start = TODAY.replace(year=TODAY.year - 6).isoformat()
    for sid, flow, key, name, group, units in config.ECB_SERIES:
        try:
            url = f"https://data-api.ecb.europa.eu/service/data/{flow}/{key}?format=csvdata&startPeriod={start}"
            obs = parse_ecb_csv(http_get(url, timeout=60).decode("utf-8", "replace"))
            if not obs:
                raise RuntimeError("no observations")
            freq = "M" if flow == "ICP" else "D"
            keep_from = TODAY.replace(year=TODAY.year - (6 if freq == "M" else 3)).isoformat()
            obs = [(d, round(v, 4)) for d, v in obs if d >= keep_from]
            series.append({"id": sid, "name": name, "group": group, "units": units, "freq": freq, "transform": None,
                           "source_key": f"{flow}.{key}", **summarize(obs), "history": obs})
        except Exception as e:  # noqa: BLE001
            errors.append(f"{sid}: {e}")
        time.sleep(0.3)
    if not series:
        raise RuntimeError("; ".join(errors))
    write_json("ecb.json", {"source": "European Central Bank Data Portal", "source_url": "https://data.ecb.europa.eu/",
                            "updated": now_iso(), "series": series, "errors": errors})
    return f"{len(series)} series" + (f", {len(errors)} failed" if errors else "")


# ---------------------------------------------------------------- Federal Reserve press / speeches (RSS)
def parse_rss(xml_bytes: bytes, kind: str) -> list[dict]:
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    root = ET.fromstring(xml_bytes)
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        pub = it.findtext("pubDate")
        try:
            d = parsedate_to_datetime(pub).astimezone(dt.timezone.utc).isoformat() if pub else None
        except (TypeError, ValueError):
            d = None
        cat = (it.findtext("category") or "").strip()
        if title:
            items.append({"title": title, "link": link, "date": d, "kind": kind, "category": cat})
    return items


def run_fednews():
    items, errors = [], []
    for kind, url in config.FED_FEEDS:
        try:
            items += parse_rss(http_get(url), kind)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{kind}: {e}")
    if not items:
        raise RuntimeError("; ".join(errors) or "no items")
    items.sort(key=lambda x: x["date"] or "", reverse=True)
    write_json("fed_news.json", {"source": "Federal Reserve Board RSS feeds", "source_url": "https://www.federalreserve.gov/feeds/feeds.htm",
                                 "updated": now_iso(), "items": items[:40], "errors": errors})
    return f"{len(items[:40])} items"


# ---------------------------------------------------------------- FRED release calendar (optional key)
def run_fredcal():
    key = os.environ.get("FRED_API_KEY", "").strip()
    if not key:
        raise RuntimeError("skipped: add a free FRED_API_KEY secret to enable the US release calendar")
    q = urllib.parse.urlencode({"api_key": key, "file_type": "json", "include_release_dates_with_no_data": "true",
                                "realtime_start": (TODAY - dt.timedelta(days=3)).isoformat(),
                                "realtime_end": (TODAY + dt.timedelta(days=45)).isoformat(),
                                "order_by": "release_date", "sort_order": "asc", "limit": "1000"})
    data = json.loads(http_get(f"https://api.stlouisfed.org/fred/releases/dates?{q}"))
    out = []
    for r in data.get("release_dates", []):
        name = r.get("release_name", "")
        out.append({"date": r.get("date"), "id": r.get("release_id"), "name": name,
                    "major": any(k.lower() in name.lower() for k in config.MAJOR_RELEASES)})
    write_json("econ_calendar.json", {"source": "FRED release calendar (St. Louis Fed)",
                                      "source_url": "https://fred.stlouisfed.org/releases/calendar",
                                      "updated": now_iso(), "releases": out})
    return f"{len(out)} release dates"


# ---------------------------------------------------------------- Investing.com CSV imports
def parse_investing_csv(text: str) -> list[tuple[str, float]]:
    """Investing.com 'Historical Data' download: Date,Price,Open,High,Low,Vol.,Change %.
    Dates are MM/DD/YYYY (US site) or e.g. 'Nov 20, 2026'; numbers may carry thousands separators."""
    out = []
    for row in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        row = {(k or "").strip().strip('"'): v for k, v in row.items()}
        raw_d = (row.get("Date") or "").strip()
        v = fnum(row.get("Price") or row.get("Close"))
        d = None
        for fmt in ("%m/%d/%Y", "%b %d, %Y", "%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
            try:
                d = dt.datetime.strptime(raw_d, fmt).date().isoformat()
                break
            except ValueError:
                continue
        if d and v is not None:
            out.append((d, v))
    return sorted(set(out))


def run_imports():
    folder = DATA / "imports"
    files = sorted(folder.glob("*.csv")) if folder.exists() else []
    series = []
    for f in files:
        obs = parse_investing_csv(f.read_text(encoding="utf-8", errors="replace"))
        if len(obs) < 2:
            continue
        name = f.stem.replace(" Historical Data", "").strip()
        sid = "".join(ch for ch in name.upper() if ch.isalnum())[:24] or "IMPORT"
        series.append({"id": sid, "name": name, "group": "Imported", "units": "idx", "freq": "D", "transform": None,
                       "file": f.name, **summarize(obs), "history": obs})
    write_json("imports.json", {"source": "Investing.com historical data (CSV files in data/imports/)",
                                "source_url": "https://www.investing.com/", "updated": now_iso(), "series": series})
    return f"{len(series)} files" if files else "no CSVs in data/imports/ (optional)"


# ---------------------------------------------------------------- IMF PortWatch chokepoints
def arcgis_query(url: str, params: dict, page: int = 10000) -> list[dict]:
    out, offset = [], 0
    while True:
        q = urllib.parse.urlencode({**params, "f": "json", "resultOffset": offset, "resultRecordCount": page})
        data = json.loads(http_get(f"{url}?{q}", timeout=90))
        if "error" in data:
            raise RuntimeError(f"ArcGIS error: {data['error']}")
        feats = data.get("features", [])
        out += [f.get("attributes", {}) for f in feats]
        if not data.get("exceededTransferLimit") or not feats:
            return out
        offset += len(feats)


def pw_date(v) -> str | None:
    """PortWatch 'date' is a DateOnly field: 'YYYY-MM-DD' string, or epoch ms on older services."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return dt.datetime.fromtimestamp(v / 1000, dt.timezone.utc).date().isoformat()
    return str(v)[:10]


def build_portwatch(meta_rows: list[dict], daily_rows: list[dict], days: int) -> list[dict]:
    meta = {r["portid"]: r for r in meta_rows if r.get("portid")}
    by = {}
    for r in daily_rows:
        d = pw_date(r.get("date"))
        if not d or not r.get("portid"):
            continue
        by.setdefault(r["portid"], {})[d] = [d, r.get("n_tanker") or 0, r.get("n_container") or 0, r.get("n_dry_bulk") or 0,
                                              r.get("n_general_cargo") or 0, r.get("n_roro") or 0, r.get("n_total") or 0,
                                              r.get("capacity_tanker") or 0, r.get("capacity") or 0]
    out = []
    for pid, rows in by.items():
        series = [rows[d] for d in sorted(rows)][-days:]
        m = meta.get(pid, {})
        name = m.get("portname") or next((r.get("portname") for r in daily_rows if r.get("portid") == pid), pid)
        if m.get("lat") is None or m.get("lon") is None:
            continue  # can't place it on the globe
        out.append({"id": pid, "name": name, "fullname": m.get("fullname"), "lat": m["lat"], "lon": m["lon"],
                    "industries": [m.get(k) for k in ("industry_top1", "industry_top2", "industry_top3") if m.get(k)],
                    "annual_tanker": m.get("vessel_count_tanker"), "annual_total": m.get("vessel_count_total"),
                    **chokepoint_stats(series), "daily": series})
    return sorted(out, key=lambda c: -(c.get("tanker_7d") or 0))


def chokepoint_stats(series: list[list]) -> dict:
    """7-day averages for the latest week and the same week a year earlier (by calendar date)."""
    if not series:
        return {}
    last = dt.date.fromisoformat(series[-1][0])
    idx = {r[0]: r for r in series}

    def avg(end: dt.date, col: int):
        vals = [idx[(end - dt.timedelta(days=k)).isoformat()][col] for k in range(7)
                if (end - dt.timedelta(days=k)).isoformat() in idx]
        return round(sum(vals) / len(vals), 1) if len(vals) >= 5 else None

    ya = last - dt.timedelta(days=364)  # same weekday a year earlier
    res = {"as_of": series[-1][0]}
    for key, col in (("tanker", 1), ("container", 2), ("dry_bulk", 3), ("total", 6), ("tanker_dwt", 7)):
        now, then = avg(last, col), avg(ya, col)
        res[f"{key}_7d"] = now
        res[f"{key}_yoy"] = round((now / then - 1) * 100, 1) if now is not None and then else None
    return res


def run_portwatch():
    meta = arcgis_query(config.PORTWATCH_META, {"where": "1=1", "outFields": "*", "returnGeometry": "false"})
    start = TODAY - dt.timedelta(days=config.PORTWATCH_DAYS + 14)
    fields = "date,portid,portname,n_tanker,n_container,n_dry_bulk,n_general_cargo,n_roro,n_total,capacity_tanker,capacity"
    daily = arcgis_query(config.PORTWATCH_DAILY, {"where": f"year >= {start.year}", "outFields": fields,
                                                  "orderByFields": "ObjectId", "returnGeometry": "false"})
    daily = [r for r in daily if (pw_date(r.get("date")) or "") >= start.isoformat()]
    cps = build_portwatch(meta, daily, config.PORTWATCH_DAYS)
    if not cps:
        raise RuntimeError("no chokepoint rows")
    write_json("portwatch.json", {"source": "IMF PortWatch (UN Global Platform AIS data)", "source_url": "https://portwatch.imf.org/",
                                  "citation": "Sources: UN Global Platform; IMF PortWatch (portwatch.imf.org).",
                                  "updated": now_iso(), "chokepoints": cps})
    return f"{len(cps)} chokepoints, data to {max(c['as_of'] for c in cps)}"


# ---------------------------------------------------------------- AIS snapshot (AISStream.io)
def ais_category(ship_type) -> str | None:
    """ITU AIS ship type codes: 80-89 tanker, 70-79 cargo."""
    try:
        t = int(ship_type)
    except (TypeError, ValueError):
        return None
    return "tanker" if 80 <= t <= 89 else "cargo" if 70 <= t <= 79 else None


def ais_ingest(msg: dict, positions: dict, types: dict, now: str) -> None:
    """Fold one AISStream message into positions {mmsi: [lon, lat, sog, cog, time]} and the type cache."""
    mtype = msg.get("MessageType")
    meta = msg.get("MetaData") or msg.get("Metadata") or {}
    body = (msg.get("Message") or {}).get(mtype) or {}
    mmsi = str(meta.get("MMSI") or body.get("UserID") or "")
    if not mmsi:
        return
    if mtype in ("PositionReport", "StandardClassBPositionReport", "ExtendedClassBPositionReport"):
        lat = body.get("Latitude", meta.get("latitude"))
        lon = body.get("Longitude", meta.get("longitude"))
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
            return  # 91/181 = "not available" in AIS
        positions[mmsi] = [round(lon, 4), round(lat, 4), body.get("Sog"), body.get("Cog"), meta.get("time_utc", now)]
        if meta.get("ShipName"):
            types.setdefault(mmsi, {}).setdefault("name", str(meta["ShipName"]).strip())
    elif mtype == "ShipStaticData":
        e = types.setdefault(mmsi, {})
        e.update({"type": body.get("Type"), "name": (body.get("Name") or meta.get("ShipName") or "").strip(),
                  "dest": (body.get("Destination") or "").strip(), "draught": body.get("MaximumStaticDraught"),
                  "imo": body.get("ImoNumber") or None, "seen": now})
        dim = body.get("Dimension") or {}
        if dim.get("A") is not None and dim.get("B") is not None:
            e["len"] = (dim.get("A") or 0) + (dim.get("B") or 0)


def ais_snapshot(positions: dict, types: dict) -> dict:
    tankers, cargo = [], []
    for mmsi, (lon, lat, sog, cog, t) in positions.items():
        info = types.get(mmsi, {})
        cat = ais_category(info.get("type"))
        if cat == "tanker" and len(tankers) < config.AIS_MAX_TANKERS:
            tankers.append([lon, lat, sog, cog, mmsi, info.get("name") or "", info.get("dest") or "", info.get("draught"), info.get("len"), t])
        elif cat == "cargo" and len(cargo) < config.AIS_MAX_CARGO:
            cargo.append([lon, lat, sog, cog])
    return {"tankers": tankers, "cargo": cargo, "positions_seen": len(positions),
            "typed": sum(1 for m in positions if ais_category(types.get(m, {}).get("type")))}


def run_ships():
    key = os.environ.get("AISSTREAM_API_KEY", "").strip()
    if not key:
        raise RuntimeError("skipped: add a free AISSTREAM_API_KEY secret (aisstream.io) to plot live tankers")
    import asyncio
    try:
        import websockets
    except ImportError as e:
        raise RuntimeError("the 'websockets' package is required (pip install websockets)") from e
    cache_path = DATA / "ship_types.json"
    types = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    positions, now = {}, now_iso()

    async def listen():
        async with websockets.connect("wss://stream.aisstream.io/v0/stream", max_size=2**22, open_timeout=20) as ws:
            await ws.send(json.dumps({"APIKey": key, "BoundingBoxes": [[[-90, -180], [90, 180]]],
                                      "FilterMessageTypes": ["PositionReport", "ShipStaticData"]}))
            end = time.time() + config.AIS_SECONDS
            while time.time() < end:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=max(1, end - time.time()))
                except asyncio.TimeoutError:
                    break
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if "error" in msg:
                    raise RuntimeError(f"AISStream: {msg['error']}")
                ais_ingest(msg, positions, types, now)

    asyncio.run(listen())
    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=config.AIS_TYPE_CACHE_DAYS)).isoformat()
    types = {k: v for k, v in types.items() if (v.get("seen") or now) >= cutoff and v.get("type") is not None}
    cache_path.write_text(json.dumps(types, separators=(",", ":")))
    snap = ais_snapshot(positions, types)
    if not positions:
        raise RuntimeError("no AIS positions received")
    write_json("ships.json", {"source": "AISStream.io (terrestrial AIS network)", "source_url": "https://aisstream.io/",
                              "updated": now, "window_seconds": config.AIS_SECONDS, **snap})
    return f"{len(snap['tankers'])} tankers, {len(snap['cargo'])} cargo of {snap['positions_seen']} vessels heard"


# ---------------------------------------------------------------- Ownership (OWN)
def _cache(name: str) -> dict:
    f = DATA / name
    try:
        return json.loads(f.read_text()) if f.exists() else {}
    except ValueError:
        return {}


def _save_cache(name: str, obj) -> None:
    (DATA / name).write_text(json.dumps(obj, separators=(",", ":")))


def openfigi_tickers(cusips: list[str]) -> dict:
    """CUSIP -> US ticker via OpenFIGI (free; 25 req/min without a key, 10 IDs per request)."""
    key = os.environ.get("OPENFIGI_API_KEY", "").strip()
    out, batch = {}, (100 if key else 10)
    for i in range(0, len(cusips), batch):
        chunk = cusips[i:i + batch]
        body = json.dumps([{"idType": "ID_CUSIP", "idValue": c, "exchCode": "US"} for c in chunk]).encode()
        headers = {"Content-Type": "application/json", "User-Agent": DEFAULT_UA}
        if key:
            headers["X-OPENFIGI-APIKEY"] = key
        try:
            req = urllib.request.Request("https://api.openfigi.com/v3/mapping", data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=30) as r:
                res = json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            print(f"  OpenFIGI unavailable ({e}); falling back to largest-holding share class", file=sys.stderr)
            return out
        for c, item in zip(chunk, res):
            d = (item.get("data") or [{}])[0]
            if d.get("ticker"):
                out[c] = d["ticker"]
        time.sleep(0.3 if key else 2.6)
    return out


def own_13f(companies: list[dict], ua: str) -> dict:
    import ownership as own
    import tempfile
    page = http_get("https://www.sec.gov/dera/data/form-13f", ua=ua).decode("utf-8", "replace")
    urls = own.latest_13f_zip_urls(page, 2)
    if len(urls) < 2:
        raise RuntimeError("could not find two 13F data-set zips on sec.gov")
    tickers = sorted(c["ticker"] for c in companies)
    cache = _cache("own13f_cache.json")
    if cache.get("urls") == urls and cache.get("tickers") == tickers:
        return cache["result"]
    keys = {own.norm_name(c["name"]) for c in companies}
    quarters = []
    for url in urls:  # newest first
        with tempfile.TemporaryFile() as tmp:
            tmp.write(http_get(url, ua=ua, timeout=300))
            tmp.seek(0)
            with zipfile.ZipFile(tmp) as zf:
                period, acc_to_cik, names = own.pick_filings(own.read_tsv(zf, "SUBMISSION.tsv"), own.read_tsv(zf, "COVERPAGE.tsv"))
                agg = own.aggregate_holdings(own.read_tsv(zf, "INFOTABLE.tsv"), acc_to_cik, keys)
        quarters.append({"period": period, "agg": agg, "names": names, "url": url})
        time.sleep(1)
    cur, prev = quarters
    cusips = sorted({cu for q in quarters for by in q["agg"].values() for cu in by})
    figi = openfigi_tickers(cusips)
    names = {**prev["names"], **cur["names"]}
    result = {}
    for c in companies:
        k = own.norm_name(c["name"])
        by_cur, by_prev = cur["agg"].get(k, {}), prev["agg"].get(k, {})
        cusip = own.choose_cusip(c["ticker"], by_cur, figi)
        if not cusip:
            continue
        tbl = own.holder_table(by_cur.get(cusip, {}), by_prev.get(cusip, {}), names, c.get("shares_out"), config.OWN_TOP_HOLDERS)
        result[c["ticker"]] = {"period": cur["period"], "prev_period": prev["period"], "cusip": cusip,
                               "figi_ticker": figi.get(cusip), "source_zip": cur["url"], **tbl}
    _save_cache("own13f_cache.json", {"urls": urls, "tickers": tickers, "result": result})
    return result


def own_insiders(cik: str, recent: dict, ua: str, cache: dict) -> dict:
    import ownership as own
    cut = (TODAY - dt.timedelta(days=config.OWN_INSIDER_DAYS)).isoformat()
    txs, n = [], 0
    for i, form in enumerate(recent.get("form", [])):
        if form != "4" or recent["filingDate"][i] < cut:
            continue
        if n >= config.OWN_MAX_FORM4:
            break
        n += 1
        acc = recent["accessionNumber"][i]
        if acc not in cache:
            try:
                time.sleep(0.12)
                cache[acc] = own.parse_form4(http_get(own.raw_form4_url(cik, acc, recent["primaryDocument"][i]), ua=ua))
            except Exception as e:  # noqa: BLE001
                print(f"  form 4 {acc}: {e}", file=sys.stderr)
                continue
        for t in cache[acc]:
            txs.append({**t, "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{recent['primaryDocument'][i]}"})
    txs.sort(key=lambda x: x["date"], reverse=True)
    return {"summary": own.insider_summary(txs, 90, TODAY), "rows": txs[:80]}


def own_beneficial(cik: str, recent: dict, ua: str, cache: dict) -> list:
    import ownership as own
    out = []
    for i, form in enumerate(recent.get("form", [])):
        if form not in own.BENEFICIAL_FORMS:
            continue
        acc = recent["accessionNumber"][i]
        if acc not in cache:
            try:
                time.sleep(0.12)
                txt = http_get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{acc}.txt", ua=ua)
                cache[acc] = own.filed_by_name(txt[:20000].decode("utf-8", "replace"))
            except Exception:  # noqa: BLE001
                cache[acc] = None
        out.append({"form": form, "filed": recent["filingDate"][i], "holder": cache[acc],
                    "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{recent['primaryDocument'][i]}"})
        if len(out) >= config.OWN_MAX_13DG:
            break
    return out


def own_gleif(ticker: str, sec_name: str, cache: dict) -> dict | None:
    import ownership as own
    hit = cache.get(ticker)
    if hit and hit.get("at", "") >= (TODAY - dt.timedelta(days=config.GLEIF_REFRESH_DAYS)).isoformat():
        return hit["data"]
    api = "https://api.gleif.org/api/v1"
    get = lambda path: json.loads(http_get(api + path, timeout=45))  # noqa: E731
    lei = config.LEI_OVERRIDES.get(ticker)
    rec = None
    if lei:
        rec = get(f"/lei-records/{lei}").get("data")
    else:
        for q in (f"filter[entity.legalName]={urllib.parse.quote(sec_name)}", f"filter[fulltext]={urllib.parse.quote(sec_name)}"):
            rec = own.gleif_pick(get(f"/lei-records?{q}&page[size]=25").get("data", []), sec_name)
            if rec:
                break
    if not rec:
        data = None
    else:
        lei = rec["id"]
        kids, total = [], None
        for page in range(1, 4):
            res = get(f"/lei-records/{lei}/ultimate-children?page[size]=200&page[number]={page}")
            kids += res.get("data", [])
            total = (res.get("meta", {}).get("pagination", {}) or {}).get("total", total)
            if page >= ((res.get("meta", {}).get("pagination", {}) or {}).get("lastPage") or 1):
                break
            time.sleep(0.3)
        parent = None
        try:
            p = get(f"/lei-records/{lei}/ultimate-parent").get("data")
            if p:
                parent = {"lei": p["id"], "name": p["attributes"]["entity"]["legalName"]["name"]}
        except Exception:  # noqa: BLE001
            parent = None  # 404 = no reported parent
        a = rec["attributes"]
        data = {"lei": lei, "legal_name": a["entity"]["legalName"]["name"], "jurisdiction": a["entity"].get("jurisdiction"),
                "status": a.get("registration", {}).get("status"), "ultimate_parent": parent,
                "children": own.gleif_children_summary(kids, total), "url": f"https://search.gleif.org/#/record/{lei}"}
    cache[ticker] = {"at": TODAY.isoformat(), "data": data}
    return data


def own_ex21(cik: str, recent: dict, ua: str, cache: dict) -> dict | None:
    import ownership as own
    i = next((k for k, f in enumerate(recent.get("form", [])) if f in ("10-K", "20-F")), None)
    if i is None:
        return None
    acc = recent["accessionNumber"][i]
    if acc in cache:
        return cache[acc]
    folder = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}"
    try:
        idx = json.loads(http_get(f"{folder}/index.json", ua=ua))
        names = [it["name"] for it in idx.get("directory", {}).get("item", [])]
        ex = next((n for n in names if re.search(r"ex-?21", n, re.I) and n.lower().endswith((".htm", ".html"))), None)
        if not ex:
            cache[acc] = None
            return None
        time.sleep(0.12)
        rows = own.parse_ex21(http_get(f"{folder}/{ex}", ua=ua).decode("utf-8", "replace"))
        juris = {}
        for _, j in rows:
            juris[j] = juris.get(j, 0) + 1
        cache[acc] = {"filed": recent["filingDate"][i], "url": f"{folder}/{ex}", "count": len(rows),
                      "by_jurisdiction": sorted(juris.items(), key=lambda x: -x[1])[:25], "rows": rows[:300]}
    except Exception as e:  # noqa: BLE001
        print(f"  ex-21 {acc}: {e}", file=sys.stderr)
        return None
    return cache[acc]


def run_ownership():
    ua = sec_ua()
    fil = json.loads((DATA / "filings.json").read_text()) if (DATA / "filings.json").exists() else {}
    companies = fil.get("companies", [])
    if not companies:
        raise RuntimeError("needs data/filings.json from the edgar feed first")
    ins_cache, ben_cache = _cache("insider_cache.json"), _cache("beneficial_cache.json")
    gl_cache, ex_cache = _cache("gleif_cache.json"), _cache("ex21_cache.json")
    errors = []
    try:
        inst = own_13f(companies, ua)
    except Exception as e:  # noqa: BLE001
        errors.append(f"13F: {e}")
        inst = (_cache("own13f_cache.json") or {}).get("result", {})
    out = {}
    for c in companies:
        cik, t = c["cik"], c["ticker"]
        entry = {"name": c["name"], "cik": cik, "shares_out": c.get("shares_out"), "inst": inst.get(t)}
        try:
            time.sleep(0.15)
            recent = json.loads(http_get(f"https://data.sec.gov/submissions/CIK{cik}.json", ua=ua)).get("filings", {}).get("recent", {})
            entry["insiders"] = own_insiders(cik, recent, ua, ins_cache)
            entry["beneficial"] = own_beneficial(cik, recent, ua, ben_cache)
            entry["ex21"] = own_ex21(cik, recent, ua, ex_cache)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{t} filings: {e}")
        try:
            entry["gleif"] = own_gleif(t, c["name"], gl_cache)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{t} GLEIF: {e}")
        out[t] = entry
    # keep caches bounded
    for name, cache, keep in (("insider_cache.json", ins_cache, 3000), ("beneficial_cache.json", ben_cache, 2000), ("ex21_cache.json", ex_cache, 200)):
        _save_cache(name, dict(list(cache.items())[-keep:]))
    _save_cache("gleif_cache.json", gl_cache)
    write_json("ownership.json", {"source": "SEC EDGAR (13F data sets, Forms 4, 13D/13G, 10-K Ex-21) + GLEIF Level 2",
                                  "source_url": "https://www.sec.gov/dera/data/form-13f", "updated": now_iso(),
                                  "companies": out, "errors": errors})
    if not any(v.get("inst") or v.get("insiders") for v in out.values()):
        raise RuntimeError("; ".join(errors) or "no ownership data")
    return f"{len(out)} companies, 13F for {sum(1 for v in out.values() if v.get('inst'))}" + (f", {len(errors)} issues" if errors else "")


# ---------------------------------------------------------------- Supply chain (SPLC)
def splc_filing_links(cik: str, acc: str, ua: str, cache: dict) -> list:
    """Parse one 10-K's XBRL concentration disclosures (cached by accession)."""
    import supplychain as sc
    if acc in cache:
        return cache[acc]
    folder = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}"
    idx = json.loads(http_get(f"{folder}/index.json", ua=ua))
    inst, lab = sc.instance_and_label_files(idx)
    if not inst:
        cache[acc] = []
        return []
    time.sleep(0.12)
    labels = {}
    if lab:
        try:
            labels = sc.parse_labels(http_get(f"{folder}/{lab}", ua=ua, timeout=90))
        except Exception:  # noqa: BLE001
            labels = {}
        time.sleep(0.12)
    links = sc.parse_concentration(http_get(f"{folder}/{inst}", ua=ua, timeout=120), labels)
    cache[acc] = links
    return links


def latest_10k(recent: dict) -> tuple[str, str] | None:
    for i, f in enumerate(recent.get("form", [])):
        if f in ("10-K", "10-K405", "20-F", "40-F"):
            return recent["accessionNumber"][i], recent["filingDate"][i]
    return None


def run_splc():
    import ownership as own
    import supplychain as sc
    ua = sec_ua()
    prev = _cache("splc.json") if (DATA / "splc.json").exists() else {}
    if prev.get("built") and prev["built"] >= (TODAY - dt.timedelta(days=config.SPLC_REFRESH_DAYS)).isoformat() and not os.environ.get("SPLC_FORCE"):
        return f"fresh (built {prev['built']}), next rebuild after {config.SPLC_REFRESH_DAYS} days"
    fil = json.loads((DATA / "filings.json").read_text()) if (DATA / "filings.json").exists() else {}
    companies = fil.get("companies", [])
    if not companies:
        raise RuntimeError("needs data/filings.json from the edgar feed first")
    tick = json.loads(http_get("https://www.sec.gov/files/company_tickers.json", ua=ua))
    all_names = {}
    for v in tick.values():
        all_names.setdefault(own.norm_name(v["title"]), v["ticker"].upper())
    wl = {own.norm_name(c["name"]): c["ticker"] for c in companies}
    fcache = _cache("splc_filing_cache.json")
    errors, out = [], {}
    start = (TODAY - dt.timedelta(days=config.SPLC_LOOKBACK_DAYS)).isoformat()

    def resolve(name):
        n = own.norm_name(name)
        return all_names.get(n) or sc.match_counterparty(name, wl)

    for c in companies:
        t, cik = c["ticker"], c["cik"]
        entry = {"name": c["name"], "customers": [], "suppliers": [], "reverse": [], "filing": None}
        try:
            time.sleep(0.15)
            recent = json.loads(http_get(f"https://data.sec.gov/submissions/CIK{cik}.json", ua=ua)).get("filings", {}).get("recent", {})
            k = latest_10k(recent)
            if k:
                acc, filed = k
                links = splc_filing_links(cik, acc, ua, fcache)
                entry["filing"] = {"acc": acc, "filed": filed, "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/"}
                for l in links:
                    row = {**l, "ticker": None if l["anonymized"] else resolve(l["name"])}
                    (entry["suppliers"] if l["rel"] == "supplier" else entry["customers"]).append(row)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{t} own 10-K: {e}")
        # reverse: who names this company as a major customer?
        try:
            seen, cands = set(), []
            for phrase in sc.name_variants(c["name"]):
                q = urllib.parse.urlencode({"q": f'"{phrase}"', "forms": "10-K", "dateRange": "custom", "startdt": start, "enddt": TODAY.isoformat()})
                time.sleep(0.3)
                hits = json.loads(http_get(f"https://efts.sec.gov/LATEST/search-index?{q}", ua=ua)).get("hits", {}).get("hits", [])
                for h in hits:
                    src = h.get("_source", {})
                    hcik = (src.get("ciks") or [None])[0]
                    if not hcik or int(hcik) == int(cik) or hcik in seen:
                        continue
                    seen.add(hcik)
                    cands.append((hcik, src.get("adsh"), (src.get("display_names") or [""])[0], src.get("file_date")))
                if len(cands) >= config.SPLC_REVERSE_CANDIDATES:
                    break
            for hcik, adsh, disp, fdate in cands[:config.SPLC_REVERSE_CANDIDATES]:
                try:
                    links = splc_filing_links(hcik, adsh, ua, fcache)
                except Exception:  # noqa: BLE001
                    continue
                for l in links:
                    if l["rel"] == "customer" and not l["anonymized"] and sc.match_counterparty(l["name"], {own.norm_name(c["name"]): t}):
                        m = re.match(r"(.+?)\s+\(([^)]*)\)\s+\(CIK", disp or "")
                        sup_name = m.group(1).strip() if m else (disp or hcik)
                        sup_tkr = m.group(2).split(",")[0].strip() if m and m.group(2) else None
                        entry["reverse"].append({"supplier": sup_name, "ticker": sup_tkr, "cik": hcik, "pct": l["pct"], "basis": l["basis"],
                                                 "end": l["end"], "label": l["name"], "filed": fdate,
                                                 "url": f"https://www.sec.gov/Archives/edgar/data/{int(hcik)}/{adsh.replace('-', '')}/"})
            entry["reverse"].sort(key=lambda r: -(r["pct"] or 0))
            entry["candidates_checked"] = len(cands[:config.SPLC_REVERSE_CANDIDATES])
        except Exception as e:  # noqa: BLE001
            errors.append(f"{t} reverse search: {e}")
        out[t] = entry
    _save_cache("splc_filing_cache.json", dict(list(fcache.items())[-1500:]))
    write_json("splc.json", {"source": "SEC EDGAR XBRL concentration-risk disclosures + EDGAR full-text search",
                             "source_url": "https://www.sec.gov/edgar/search/", "updated": now_iso(), "built": TODAY.isoformat(),
                             "companies": out, "errors": errors})
    n_links = sum(len(v["customers"]) + len(v["suppliers"]) + len(v["reverse"]) for v in out.values())
    return f"{len(out)} companies, {n_links} links" + (f", {len(errors)} issues" if errors else "")

# ---------------------------------------------------------------- main
def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


SOURCES = {"fred": run_fred, "curve": run_curve, "auctions": run_auctions, "rates": run_rates,
           "fomc": run_fomc, "edgar": run_edgar, "liquidity": run_liquidity, "cot": run_cot, "ecb": run_ecb,
           "fednews": run_fednews, "fredcal": run_fredcal, "imports": run_imports,
           "portwatch": run_portwatch, "ships": run_ships, "ownership": run_ownership, "splc": run_splc}
OPTIONAL = {"fredcal", "ships"}  # a skipped optional feed is not counted as a failure


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma list of: " + ",".join(SOURCES))
    args = ap.parse_args()
    chosen = args.only.split(",") if args.only else list(SOURCES)

    meta_path = DATA / "meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {"sources": {}}
    failures = 0
    for name in chosen:
        t0 = time.time()
        print(f"[{name}] ...", flush=True)
        try:
            msg = SOURCES[name]()
            meta["sources"][name] = {"ok": True, "at": now_iso(), "msg": msg}
            print(f"[{name}] ok: {msg} ({time.time() - t0:.1f}s)")
        except Exception as e:  # noqa: BLE001
            if name in OPTIONAL and str(e).startswith("skipped"):
                meta["sources"][name] = {"ok": None, "at": now_iso(), "msg": str(e)}
                print(f"[{name}] {e}")
                continue
            failures += 1
            prev = meta["sources"].get(name, {})
            meta["sources"][name] = {"ok": False, "at": now_iso(), "msg": str(e)[:300],
                                     "last_ok": prev.get("at") if prev.get("ok") else prev.get("last_ok")}
            print(f"[{name}] FAILED: {e}", file=sys.stderr)
            traceback.print_exc()
    meta["updated"] = now_iso()
    write_json("meta.json", meta)
    # Exit non-zero only if everything failed, so one flaky source never blocks the others' update.
    sys.exit(1 if failures == len(chosen) else 0)


if __name__ == "__main__":
    main()
