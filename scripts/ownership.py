"""Ownership data for the OWN function, from free primary sources.

  13F institutional holders    SEC Form 13F quarterly data sets (TSV in zip)      quarterly, ~45-day filing lag
  Insider transactions         SEC Form 4 XML filings                              daily
  5%+ holders                  Schedule 13D / 13G filings (subject company)        daily
  Corporate family tree        GLEIF Level 2 (who owns whom) via api.gleif.org     weekly
  Subsidiary list              10-K Exhibit 21                                     on each new 10-K
  CUSIP -> ticker check        OpenFIGI mapping API (free, optional key)

Everything is pure-function where possible so it can be tested offline (see tests/).
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

# ----------------------------------------------------------------------------- names
SUFFIXES = {"INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "LIMITED", "PLC", "LLC", "LP", "SA",
            "AG", "NV", "SE", "THE", "DEL", "NEW", "HOLDINGS", "HLDGS", "COM", "CL", "CLASS", "A", "B", "C", "TR"}


def norm_name(s: str) -> str:
    """'Berkshire Hathaway Inc /DE/' -> 'BERKSHIREHATHAWAY'; 'JPMORGAN CHASE & CO' -> 'JPMORGANCHASE'."""
    s = re.sub(r"/[A-Z]{2}/", " ", (s or "").upper())
    s = s.replace("&", " ").replace("'", "")
    toks = [t for t in re.split(r"[^A-Z0-9]+", s) if t]
    while toks and toks[-1] in SUFFIXES:
        toks.pop()
    toks = [t for t in toks if t != "THE"]
    return "".join(toks)


def parse_13f_date(s: str) -> str | None:
    s = (s or "").strip()
    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%m-%d-%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


# ----------------------------------------------------------------------------- 13F
def latest_13f_zip_urls(page_html: str, n: int = 2) -> list[str]:
    """Find the newest data-set zip links on sec.gov/dera/data/form-13f."""
    links = re.findall(r'href="([^"]+_form13f\.zip)"', page_html, flags=re.I)
    links = list(dict.fromkeys(links))

    def key(u):
        m = re.search(r"(\d{2})([a-z]{3})(\d{4})-(\d{2})([a-z]{3})(\d{4})_form13f", u, re.I)
        if m:
            return dt.datetime.strptime(f"{m.group(4)}{m.group(5)}{m.group(6)}", "%d%b%Y")
        m = re.search(r"(\d{4})q(\d)_form13f", u, re.I)
        return dt.datetime(int(m.group(1)), int(m.group(2)) * 3, 1) if m else dt.datetime.min

    links.sort(key=key, reverse=True)
    return [u if u.startswith("http") else "https://www.sec.gov" + u for u in links[:n]]


def read_tsv(zf: zipfile.ZipFile, name: str):
    member = next((m for m in zf.namelist() if m.upper().endswith(name.upper())), None)
    if not member:
        raise RuntimeError(f"{name} not in 13F zip")
    with zf.open(member) as fh:
        yield from csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8", errors="replace"), delimiter="\t", quoting=csv.QUOTE_NONE)


def pick_filings(sub_rows, cover_rows):
    """Choose which accession numbers represent each manager's holdings for the dominant period.
    Rules: latest original 13F-HR per (CIK, period); a later RESTATEMENT amendment replaces it;
    NEW HOLDINGS amendments are added on top."""
    cover = {r["ACCESSION_NUMBER"]: r for r in cover_rows}
    subs = []
    for r in sub_rows:
        if r.get("SUBMISSIONTYPE") not in ("13F-HR", "13F-HR/A"):
            continue
        c = cover.get(r["ACCESSION_NUMBER"], {})
        subs.append({"acc": r["ACCESSION_NUMBER"], "cik": r["CIK"], "period": parse_13f_date(r.get("PERIODOFREPORT")),
                     "filed": parse_13f_date(r.get("FILING_DATE")) or "", "amend": (c.get("ISAMENDMENT") or "").upper() == "Y",
                     "amend_type": (c.get("AMENDMENTTYPE") or "").upper(), "name": (c.get("FILINGMANAGER_NAME") or "").strip()})
    periods = {}
    for s in subs:
        periods[s["period"]] = periods.get(s["period"], 0) + 1
    period = max(periods, key=periods.get) if periods else None
    chosen, names = {}, {}
    for s in sorted((s for s in subs if s["period"] == period), key=lambda s: s["filed"]):
        names[s["cik"]] = s["name"] or names.get(s["cik"], "")
        cur = chosen.setdefault(s["cik"], {"base": None, "adds": []})
        if not s["amend"] or "RESTATEMENT" in s["amend_type"]:
            cur["base"], cur["adds"] = s["acc"], []
        elif "NEW HOLDINGS" in s["amend_type"]:
            cur["adds"].append(s["acc"])
    acc_to_cik = {}
    for cik, v in chosen.items():
        for a in ([v["base"]] if v["base"] else []) + v["adds"]:
            acc_to_cik[a] = cik
    return period, acc_to_cik, names


def aggregate_holdings(info_rows, acc_to_cik: dict, issuer_keys: set):
    """issuer_keys: normalized issuer names to keep. Returns {norm_name: {cusip: {cik: [shares, value]}}} (shares only, no options)."""
    out = {}
    for r in info_rows:
        cik = acc_to_cik.get(r.get("ACCESSION_NUMBER"))
        if not cik:
            continue
        t = norm_name(r.get("NAMEOFISSUER"))
        if t not in issuer_keys or (r.get("SSHPRNAMTTYPE") or "").upper() != "SH" or (r.get("PUTCALL") or "").strip():
            continue
        try:
            sh, val = float(r.get("SSHPRNAMT") or 0), float(r.get("VALUE") or 0)
        except ValueError:
            continue
        cusip = (r.get("CUSIP") or "").upper().strip()
        slot = out.setdefault(t, {}).setdefault(cusip, {}).setdefault(cik, [0.0, 0.0])
        slot[0] += sh
        slot[1] += val
    return out


def choose_cusip(ticker: str, by_cusip: dict, figi_tickers: dict) -> str | None:
    """Pick the CUSIP that is this ticker's share class: exact OpenFIGI match first, else the largest by value."""
    want = ticker.upper().replace("-", "/")
    exact = [c for c in by_cusip if figi_tickers.get(c, "").upper().replace("-", "/") == want]
    pool = exact or list(by_cusip)
    if not pool:
        return None
    return max(pool, key=lambda c: sum(v[1] for v in by_cusip[c].values()))


def holder_table(cur: dict, prev: dict, names: dict, shares_out: float | None, top: int = 25):
    """cur/prev: {cik: [shares, value]} for one CUSIP. Returns summary + ranked tables."""
    rows = []
    for cik in set(cur) | set(prev):
        s1, v1 = cur.get(cik, [0, 0])
        s0 = prev.get(cik, [0, 0])[0]
        rows.append({"cik": cik, "name": names.get(cik) or cik, "shares": s1, "value": v1, "chg": s1 - s0,
                     "status": "new" if s0 == 0 and s1 > 0 else "exited" if s1 == 0 and s0 > 0 else ""})
    held = [r for r in rows if r["shares"] > 0]
    held.sort(key=lambda r: -r["shares"])
    tot_sh = sum(r["shares"] for r in held)
    for r in rows:
        r["pct_out"] = round(r["shares"] / shares_out * 100, 3) if shares_out else None
    compact = lambda r: [r["name"], r["cik"], round(r["shares"]), round(r["value"]), r["pct_out"], round(r["chg"]), r["status"]]  # noqa: E731
    return {"holders": len(held), "total_shares": round(tot_sh), "total_value": round(sum(r["value"] for r in held)),
            "inst_pct_out": round(tot_sh / shares_out * 100, 1) if shares_out else None,
            "new_positions": sum(1 for r in rows if r["status"] == "new"), "exited": sum(1 for r in rows if r["status"] == "exited"),
            "prev_holders": len([1 for c in prev if prev[c][0] > 0]),
            "top": [compact(r) for r in held[:top]],
            "buyers": [compact(r) for r in sorted(rows, key=lambda r: -r["chg"])[:10] if r["chg"] > 0],
            "sellers": [compact(r) for r in sorted(rows, key=lambda r: r["chg"])[:10] if r["chg"] < 0]}


# ----------------------------------------------------------------------------- Form 4
def raw_form4_url(cik: str, acc: str, primary_doc: str) -> str:
    doc = primary_doc.split("/")[-1]  # drop the 'xslF345X05/' rendering prefix
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"


def parse_form4(xml_bytes: bytes) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    t = lambda el, path: (el.findtext(path) or "").strip() if el is not None else ""  # noqa: E731
    owners, roles = [], set()
    for ro in root.findall("reportingOwner"):
        owners.append(t(ro, "reportingOwnerId/rptOwnerName"))
        rel = ro.find("reportingOwnerRelationship")
        if rel is not None:
            if t(rel, "isDirector") in ("1", "true"):
                roles.add("Director")
            if t(rel, "isOfficer") in ("1", "true"):
                roles.add(t(rel, "officerTitle") or "Officer")
            if t(rel, "isTenPercentOwner") in ("1", "true"):
                roles.add("10% owner")
    out = []
    for tx in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        def num(path):
            try:
                return float(t(tx, path))
            except ValueError:
                return None
        out.append({"owner": "; ".join(o for o in owners if o), "role": ", ".join(sorted(roles)),
                    "date": t(tx, "transactionDate/value")[:10], "code": t(tx, "transactionCoding/transactionCode"),
                    "shares": num("transactionAmounts/transactionShares/value"), "price": num("transactionAmounts/transactionPricePerShare/value"),
                    "ad": t(tx, "transactionAmounts/transactionAcquiredDisposedCode/value"),
                    "after": num("postTransactionAmounts/sharesOwnedFollowingTransaction/value"),
                    "direct": t(tx, "ownershipNature/directOrIndirectOwnership/value")})
    return out


def insider_summary(txs: list[dict], days: int = 90, today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    cut = (today - dt.timedelta(days=days)).isoformat()
    recent = [x for x in txs if x["date"] >= cut]
    val = lambda x: (x["shares"] or 0) * (x["price"] or 0)  # noqa: E731
    buys = [x for x in recent if x["code"] == "P"]
    sells = [x for x in recent if x["code"] == "S"]
    return {"days": days, "buy_value": round(sum(map(val, buys))), "sell_value": round(sum(map(val, sells))),
            "buyers": len({x["owner"] for x in buys}), "sellers": len({x["owner"] for x in sells})}


# ----------------------------------------------------------------------------- 13D / 13G
BENEFICIAL_FORMS = {"SC 13D", "SC 13D/A", "SC 13G", "SC 13G/A", "SCHEDULE 13D", "SCHEDULE 13D/A", "SCHEDULE 13G", "SCHEDULE 13G/A"}


def filed_by_name(sgml_header: str) -> str | None:
    """From the full-submission .txt header, the 'FILED BY:' company name (the holder)."""
    m = re.search(r"FILED BY:.*?COMPANY CONFORMED NAME:\s*(.+)", sgml_header, flags=re.S)
    if m:
        return m.group(1).strip().splitlines()[0].strip()
    m = re.search(r"FILER:.*?COMPANY CONFORMED NAME:\s*(.+)", sgml_header, flags=re.S)
    return m.group(1).strip().splitlines()[0].strip() if m else None


# ----------------------------------------------------------------------------- Exhibit 21
def parse_ex21(html: str, limit: int = 600) -> list[list[str]]:
    """Best-effort subsidiary table parse: rows of [name, jurisdiction]."""
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, flags=re.S | re.I):
        cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>|&nbsp;|&#160;|&#xa0;", " ", c)).strip()
                 for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S | re.I)]
        cells = [c.replace("&amp;", "&") for c in cells if c]
        if len(cells) < 2:
            continue
        name, juris = cells[0], cells[-1]
        if re.search(r"^(name|subsidiar|entity|company)\b", name, re.I) or re.search(r"jurisdiction|incorporat|organization", juris, re.I):
            continue
        if len(name) > 2 and len(juris) < 60:
            rows.append([name, juris])
        if len(rows) >= limit:
            break
    return rows


# ----------------------------------------------------------------------------- GLEIF
def gleif_pick(records: list[dict], sec_name: str) -> dict | None:
    want = norm_name(sec_name)
    best = None
    for r in records:
        a = r.get("attributes", {})
        nm = a.get("entity", {}).get("legalName", {}).get("name", "")
        status = a.get("registration", {}).get("status")
        if norm_name(nm) == want and status in ("ISSUED", "PENDING_TRANSFER", "PENDING_ARCHIVAL", None):
            best = r
            break
    return best


def gleif_children_summary(children: list[dict], total: int | None) -> dict:
    countries, names = {}, []
    for c in children:
        e = c.get("attributes", {}).get("entity", {})
        cc = (e.get("legalAddress", {}) or {}).get("country") or "?"
        countries[cc] = countries.get(cc, 0) + 1
        names.append([e.get("legalName", {}).get("name", ""), cc, c.get("id")])
    return {"total": total if total is not None else len(children), "by_country": sorted(countries.items(), key=lambda x: -x[1]),
            "sample": sorted(names)[:150]}


# ----------------------------------------------------------------------------- universe helpers (all SEC tickers)
def parse_form4_full(xml_bytes: bytes) -> tuple[int | None, list[dict]]:
    """Like parse_form4, plus the issuer CIK (a Form 4 sits under both the issuer's and the insider's CIK)."""
    root = ET.fromstring(xml_bytes)
    try:
        issuer = int((root.findtext("issuer/issuerCik") or "").strip())
    except ValueError:
        issuer = None
    return issuer, parse_form4(xml_bytes)


def parse_master_idx(text: str, forms: set | None = None) -> list[tuple[int, str, str, str, str]]:
    """EDGAR full-index master.idx -> [(cik, company name, form, date filed, accession)]."""
    out, body = [], False
    for line in text.splitlines():
        if not body:
            body = line.startswith("-----")
            continue
        parts = line.split("|")
        if len(parts) != 5:
            continue
        cik, name, form, date, fname = parts
        if forms and form not in forms:
            continue
        acc = fname.rsplit("/", 1)[-1].replace(".txt", "")
        try:
            out.append((int(cik), name.strip(), form, date.strip(), acc))
        except ValueError:
            continue
    return out


def parse_ftd(text: str) -> dict:
    """SEC fails-to-deliver file -> {CUSIP: SYMBOL} (a free, SEC-published CUSIP/ticker cross-reference)."""
    out = {}
    for line in text.splitlines()[1:]:
        p = line.split("|")
        if len(p) < 3:
            continue
        cusip, sym = p[1].strip().upper(), p[2].strip().upper()
        if len(cusip) == 9 and sym and sym.replace(".", "").replace("/", "").replace("-", "").isalnum():
            out[cusip] = sym.replace(".", "-").replace("/", "-")
    return out


def aggregate_by_cusip(info_rows, acc_to_cik: dict):
    """All 13F share positions (no options) -> ({cusip: {manager_cik: [shares, value]}}, {cusip: issuer name})."""
    out, names = {}, {}
    for r in info_rows:
        cik = acc_to_cik.get(r.get("ACCESSION_NUMBER"))
        if not cik or (r.get("SSHPRNAMTTYPE") or "").upper() != "SH" or (r.get("PUTCALL") or "").strip():
            continue
        try:
            sh, val = float(r.get("SSHPRNAMT") or 0), float(r.get("VALUE") or 0)
        except ValueError:
            continue
        cusip = (r.get("CUSIP") or "").upper().strip()
        if len(cusip) != 9:
            continue
        slot = out.setdefault(cusip, {}).setdefault(cik, [0.0, 0.0])
        slot[0] += sh
        slot[1] += val
        if cusip not in names:
            names[cusip] = (r.get("NAMEOFISSUER") or "").strip()
    return out, names


def dg_subject(parties: list, universe_ciks: set, freq: dict) -> int | None:
    """Pick the subject company of a 13D/13G from its parties: the listed company; if several are listed,
    the one that appears in the fewest 13D/G filings (big filers such as BlackRock appear in thousands)."""
    listed = [c for c, _ in parties if c in universe_ciks]
    if not listed:
        return None
    return min(listed, key=lambda c: freq.get(c, 0))
