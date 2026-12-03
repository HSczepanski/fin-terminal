"""Universe build: every SEC-registered ticker for DES / FA / CF / COMP / OWN / SPLC / INS.

The watchlist feeds in fetch_data.py call SEC APIs company by company. That doesn't scale to ~10,000 tickers,
so this script works from the SEC's bulk files and keeps incremental state between runs:

  Profile, filings, XBRL financials   submissions.zip + companyfacts.zip (rebuilt nightly by the SEC)   daily
  13F institutional holders           13F data sets, all CUSIPs; CUSIP->ticker from SEC fails-to-deliver files,
                                      issuer-name matching and OpenFIGI (budgeted, cached)               quarterly
  Insider transactions (Form 4)       each filing's XML, newest first, a fixed budget per run            every run
  5%+ holders (13D / 13G)             EDGAR full-index master files (subject + filer names)              daily
  Subsidiaries (Exhibit 21)           latest 10-K exhibit, budgeted per run                              incremental
  Supply chain (SPLC)                 Financial Statement & Notes data sets: every filer's tagged
                                      ConcentrationRiskPercentage facts; reverse links from the full graph monthly

Output (served by GitHub Pages, not committed to git):
  data/u/tickers.json        ticker index for the command bar
  data/u/co/<TICKER>.json    one file per ticker: {co, own, splc}
  data/u/comp/<SIC>.json     industry peers for COMP <ticker>
  data/u/wire.json           market-wide insider buys/sales and 13D/G filings (INS)
  data/u/meta.json           coverage and freshness

State lives in $UNIVERSE_STATE (default ~/.ucache) and is carried between runs with actions/cache.
Every phase is time-boxed and isolated; the output files are always rewritten from whatever state exists.
"""
from __future__ import annotations

import datetime as dt
import gzip
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import ownership as own  # noqa: E402
import supplychain as sc  # noqa: E402

try:
    import orjson  # 3-5x faster on the multi-GB companyfacts archive

    def jloads(b):
        return orjson.loads(b)
except ImportError:  # pragma: no cover
    def jloads(b):
        return json.loads(b)

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get("UNIVERSE_OUT", ROOT / "data" / "u"))
STATE = Path(os.environ.get("UNIVERSE_STATE", Path.home() / ".ucache"))
TODAY = dt.date.today()
T0 = time.monotonic()
BUDGET_MIN = float(os.environ.get("UNIVERSE_MINUTES", "80"))

INSIDER_DAYS = 90
DG_DAYS = 365
FORM4_BUDGET = int(os.environ.get("UNIVERSE_FORM4_BUDGET", "12000"))
EX21_BUDGET = int(os.environ.get("UNIVERSE_EX21_BUDGET", "700"))
FSN_MONTHS_PER_RUN = int(os.environ.get("UNIVERSE_FSN_MONTHS", "3"))
FIGI_BUDGET = int(os.environ.get("UNIVERSE_FIGI_BUDGET", "1500"))
FACTS_BUDGET = int(os.environ.get("UNIVERSE_FACTS_BUDGET", "3000"))  # per-company XBRL API calls per run when the bulk zip is refused
FACTS_VER = 2  # bump when financials_from_facts changes
PERIODIC = ("10-K", "10-Q", "20-F", "40-F", "10-K/A", "10-Q/A", "10-KT")
MIN_TICKERS, MIN_COMPANIES = 1000, 500  # sanity floors for the SEC bulk files
FILING_FORMS = {"10-K", "10-Q", "8-K", "10-K/A", "10-Q/A", "DEF 14A", "S-1", "20-F", "6-K", "40-F", "SC 13D", "SC 13G",
                "SCHEDULE 13D", "SCHEDULE 13G", "S-3", "424B5", "11-K", "ARS"}
ANNUAL = ("10-K", "10-K405", "10-KT", "20-F", "40-F")


def log(*a):
    print(f"[universe {time.monotonic() - T0:6.0f}s]", *a, flush=True)


def minutes_left() -> float:
    return BUDGET_MIN - (time.monotonic() - T0) / 60


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------- HTTP (SEC fair access: <= 10 requests/second)
class Limiter:
    def __init__(self, rps: float):
        self.gap, self.lock, self.next = 1.0 / rps, threading.Lock(), 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            t = max(now, self.next)
            self.next = t + self.gap
        d = t - time.monotonic()
        if d > 0:
            time.sleep(d)


SEC_LIMIT = Limiter(float(os.environ.get("SEC_RPS", "8")))


def ua() -> str:
    u = os.environ.get("SEC_USER_AGENT", "").strip()
    if "@" not in u:
        raise RuntimeError("SEC requires a contact User-Agent: set SEC_USER_AGENT='Name email@domain'")
    return u


def get(url: str, *, timeout: int = 60, retries: int = 4, sec: bool = True, headers: dict | None = None, data: bytes | None = None) -> bytes:
    last = None
    for attempt in range(retries):
        if sec:
            SEC_LIMIT.wait()
        try:
            h = {"User-Agent": ua() if sec else "FinTerminal/0.2 (open-source)", "Accept-Encoding": "identity", **(headers or {})}
            req = urllib.request.Request(url, headers=h, data=data, method="POST" if data else "GET")
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 403, 404, 410):
                break
            time.sleep((10 if e.code in (429, 503) else 2) * (attempt + 1))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


def download(url: str, dest: Path, *, timeout: int = 900, retries: int = 3) -> Path:
    """Stream a large SEC file to disk. The SEC answers 403/429 when it throttles; back off and retry."""
    last = None
    for attempt in range(retries):
        SEC_LIMIT.wait()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua(), "Accept-Encoding": "identity"})
            with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            return dest
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 404, 410) or attempt == retries - 1:
                break
            wait = 90 * (attempt + 1)
            log(f"  {url.rsplit('/', 1)[-1]}: HTTP {e.code}, retrying in {wait}s")
            time.sleep(wait)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(15)
    raise RuntimeError(f"download {url} failed: {last}")


# ---------------------------------------------------------------- state (gzip JSON)
def load(name: str, default=None):
    p = STATE / f"{name}.json.gz"
    if not p.exists():
        return {} if default is None else default
    try:
        with gzip.open(p, "rb") as f:
            return jloads(f.read())
    except Exception as e:  # noqa: BLE001
        log(f"state {name} unreadable ({e}); starting fresh")
        return {} if default is None else default


def save(name: str, obj) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = STATE / f".{name}.tmp"
    with gzip.open(tmp, "wb", compresslevel=5) as f:
        f.write(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode())
    tmp.replace(STATE / f"{name}.json.gz")


def clean_ticker(t: str) -> str | None:
    t = (t or "").upper().strip().replace(".", "-").replace("/", "-")
    return t if re.fullmatch(r"[A-Z0-9][A-Z0-9-]{0,11}", t) else None


# ---------------------------------------------------------------- phase: ticker list
def phase_tickers(st: dict) -> None:
    j = jloads(get("https://www.sec.gov/files/company_tickers_exchange.json"))
    f = j["fields"]
    rows, seen = [], set()
    for r in j["data"]:
        r = dict(zip(f, r))
        t = clean_ticker(r.get("ticker"))
        if not t or t in seen:
            continue
        seen.add(t)
        rows.append([t, (r.get("name") or "").strip(), int(r["cik"]), r.get("exchange")])
    if len(rows) < MIN_TICKERS:
        raise RuntimeError(f"ticker list looks wrong ({len(rows)} rows)")
    st["tickers"] = rows
    log(f"tickers: {len(rows)} tickers, {len({r[2] for r in rows})} companies")


# ---------------------------------------------------------------- phase: bulk submissions + companyfacts (daily)
def company_from_submissions(sub: dict, cik: int) -> dict:
    rec = sub.get("filings", {}).get("recent", {})
    forms, accs, docs, dates = rec.get("form", []), rec.get("accessionNumber", []), rec.get("primaryDocument", []), rec.get("filingDate", [])
    periods, descs, items = rec.get("reportDate", []), rec.get("primaryDocDescription", []), rec.get("items", [])
    cut4 = (TODAY - dt.timedelta(days=INSIDER_DAYS)).isoformat()
    filings, f4, tenk, periodic = [], [], None, None
    for i, form in enumerate(forms):
        acc, doc, date = accs[i], docs[i] if i < len(docs) else "", dates[i] if i < len(dates) else ""
        if form in FILING_FORMS and len(filings) < 40:
            filings.append({"form": form, "filed": date, "period": periods[i] if i < len(periods) else "",
                            "desc": descs[i] if i < len(descs) else "", "items": items[i] if i < len(items) else "",
                            "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}"})
        if form == "4" and date >= cut4 and doc:
            f4.append([acc, doc, date])
        if tenk is None and form in ANNUAL:
            tenk = [acc, date, doc]
        if periodic is None and form in PERIODIC:
            periodic = date
    return {"name": sub.get("name"), "cik": f"{cik:010d}", "sic": sub.get("sic"), "sic_desc": sub.get("sicDescription"),
            "exchange": (sub.get("exchanges") or [None])[0], "fiscal_year_end": sub.get("fiscalYearEnd"),
            "state_inc": sub.get("stateOfIncorporation"), "filings": filings, "f4": f4, "tenk": tenk, "periodic": periodic,
            "edgar_url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik:010d}&type=&dateb=&owner=include&count=40"}


def financials_from_facts(facts: dict) -> tuple[dict, float | None]:
    from fetch_data import pick_facts
    fin = {}
    for key, tags in config.XBRL_CONCEPTS.items():
        a, q = pick_facts(facts, tags, key in config.BALANCE_ITEMS)
        if a or q:
            fin[key] = {"annual": [[r["end"], r["val"], r["fy"], r["fp"]] for r in a],
                        "quarterly": [[r["end"], r["val"], r["fy"], r["fp"]] for r in q], "tag": (a or q)[-1]["tag"]}
    so = None
    dei = facts.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
    if dei:
        last_end = max(x["end"] for x in dei)
        so = sum({x.get("accn", i): x["val"] for i, x in enumerate(dei) if x["end"] == last_end}.values())
    return fin, so


def phase_bulk(st: dict) -> None:
    """Two steps with their own dates, so a throttled second download keeps the first step's work."""
    cos = load("companies")
    ciks = sorted({r[2] for r in st["tickers"]})
    if st.get("subs_date") != TODAY.isoformat() or not cos:
        with tempfile.TemporaryDirectory() as tmp:
            log("bulk: downloading submissions.zip")
            p = download("https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip", Path(tmp) / "s.zip")
            new = {}
            with zipfile.ZipFile(p) as zf:
                have = set(zf.namelist())
                for cik in ciks:
                    n = f"CIK{cik:010d}.json"
                    if n in have:
                        try:
                            new[str(cik)] = company_from_submissions(jloads(zf.read(n)), cik)
                        except Exception as e:  # noqa: BLE001
                            log(f"  submissions {cik}: {e}")
        if len(new) < MIN_COMPANIES:
            raise RuntimeError(f"submissions archive produced only {len(new)} companies")
        for k, c in new.items():  # keep yesterday's financials until today's companyfacts pass succeeds
            old = cos.get(k) or {}
            c["financials"], c["shares_out"], c["facts_at"] = old.get("financials", {}), old.get("shares_out"), old.get("facts_at")
        cos = new
        save("companies", cos)
        st["subs_date"] = TODAY.isoformat()
        log(f"bulk: {len(cos)} companies from submissions")
    if st.get("facts_ver") != FACTS_VER:  # parser changed: refetch everyone (old numbers stay until then)
        for c in cos.values():
            c["facts_at"] = None
        st["facts_ver"], st["facts_date"] = FACTS_VER, None
    if st.get("facts_date") == TODAY.isoformat():
        log("bulk: financials already refreshed today")
        return
    time.sleep(20)  # space out the two multi-GB requests
    try:
        with tempfile.TemporaryDirectory() as tmp:
            log("bulk: downloading companyfacts.zip")
            p = download("https://www.sec.gov/Archives/edgar/daily-index/bulkdata/companyfacts.zip", Path(tmp) / "f.zip", retries=1)
            n_fin = 0
            with zipfile.ZipFile(p) as zf:
                have = set(zf.namelist())
                for cik in ciks:
                    n, c = f"CIK{cik:010d}.json", cos.get(str(cik))
                    if c is None or n not in have:
                        continue
                    try:
                        c["financials"], c["shares_out"] = financials_from_facts(jloads(zf.read(n)))
                        c["facts_at"] = TODAY.isoformat()
                        n_fin += bool(c["financials"])
                    except Exception as e:  # noqa: BLE001
                        log(f"  companyfacts {cik}: {e}")
        save("companies", cos)
        st["facts_date"] = st["bulk_date"] = TODAY.isoformat()
        log(f"bulk: {n_fin} companies with XBRL financials")
    except Exception as e:  # noqa: BLE001
        log(f"bulk: companyfacts.zip unavailable ({e}); using the per-company XBRL API instead")
        facts_per_company(st, cos)


def facts_per_company(st: dict, cos: dict) -> None:
    """Fallback when the SEC refuses the bulk archive: data.sec.gov/api/xbrl/companyfacts per company,
    only for companies never fetched or with a 10-K/10-Q filed since the last fetch. Biggest companies first."""
    order = {}
    for i, (_t, _n, cik, _e) in enumerate(st["tickers"]):
        order.setdefault(str(cik), i)
    need = [k for k, c in cos.items() if not c.get("facts_at") or (c.get("periodic") and c["periodic"] > c["facts_at"])]
    need.sort(key=lambda k: (cos[k].get("facts_at") is not None, order.get(k, 1e9)))
    todo = need[:FACTS_BUDGET]
    stop_at = time.monotonic() + max(0, min(20, minutes_left() - 45)) * 60
    lock, done = threading.Lock(), [0, 0]

    def fetch(k):
        if time.monotonic() > stop_at:
            return
        try:
            facts = jloads(get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(k):010d}.json", timeout=60, retries=3))
            fin, so = financials_from_facts(facts)
        except Exception as e:  # noqa: BLE001
            if "404" not in str(e):
                return
            fin, so = {}, None  # no XBRL facts for this filer
        with lock:
            c = cos[k]
            c["financials"], c["shares_out"], c["facts_at"] = fin, so if so is not None else c.get("shares_out"), TODAY.isoformat()
            done[0] += 1
            done[1] += bool(fin)

    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(fetch, todo))
    save("companies", cos)
    left = sum(1 for c in cos.values() if not c.get("facts_at"))
    st["facts_pending"] = left
    log(f"facts: fetched {done[0]} companies ({done[1]} with financials); {left} never fetched yet")


# ---------------------------------------------------------------- phase: 13F holders for every CUSIP (quarterly)
def ftd_map(st: dict) -> dict:
    """CUSIP -> ticker from the SEC's fails-to-deliver files (last ~7 months, cached per file)."""
    cache = load("ftd")
    d = TODAY.replace(day=1)
    names = []
    for _ in range(8):
        d = (d - dt.timedelta(days=1)).replace(day=1)
        names += [f"cnsfails{d:%Y%m}a", f"cnsfails{d:%Y%m}b"]
    for n in names:
        if n in cache:
            continue
        try:
            raw = get(f"https://www.sec.gov/files/data/fails-deliver-data/{n}.zip", timeout=60, retries=2)
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                cache[n] = own.parse_ftd(zf.read(zf.namelist()[0]).decode("latin-1"))
        except Exception as e:  # noqa: BLE001
            cache[n] = None if "404" in str(e) else cache.get(n)
            if cache[n] is None and "404" not in str(e):
                cache.pop(n, None)
    keep = {k: v for k, v in cache.items() if k in names}
    save("ftd", keep)
    out = {}
    for n in sorted(k for k, v in keep.items() if v):  # older first, newer overwrite
        out.update(keep[n])
    return out


def openfigi(cusips: list[str], cache: dict, budget: int) -> int:
    key = os.environ.get("OPENFIGI_API_KEY", "").strip()
    batch, pause = (100, 0.3) if key else (10, 2.6)
    todo = [c for c in cusips if c not in cache][: (budget * 10 if key else budget)]
    done = 0
    for i in range(0, len(todo), batch):
        if minutes_left() < 25:
            break
        chunk = todo[i:i + batch]
        body = json.dumps([{"idType": "ID_CUSIP", "idValue": c, "exchCode": "US"} for c in chunk]).encode()
        h = {"Content-Type": "application/json"}
        if key:
            h["X-OPENFIGI-APIKEY"] = key
        try:
            res = jloads(get("https://api.openfigi.com/v3/mapping", sec=False, headers=h, data=body, timeout=30, retries=2))
        except Exception as e:  # noqa: BLE001
            log(f"  OpenFIGI stopped: {e}")
            break
        for c, item in zip(chunk, res):
            d = (item.get("data") or [{}])[0]
            cache[c] = clean_ticker(d.get("ticker")) if d.get("ticker") else ""
            done += 1
        time.sleep(pause)
    return done


def phase_13f(st: dict) -> None:
    page = get("https://www.sec.gov/dera/data/form-13f").decode("utf-8", "replace")
    urls = own.latest_13f_zip_urls(page, 2)
    if len(urls) < 2:
        raise RuntimeError("could not find two 13F data-set zips")
    res = load("own13f")
    figi = load("figi")
    if res.get("urls") == urls:
        pending = [c for c in res.get("unmapped", []) if c not in figi]
        if pending:
            got = openfigi(pending, figi, FIGI_BUDGET)
            save("figi", figi)
            log(f"13F: OpenFIGI looked up {got} of {len(pending)} queued CUSIPs")
        gained = sum(1 for c in res.get("unmapped", []) if figi.get(c))
        if not gained or res.get("built") == TODAY.isoformat():
            log(f"13F: up to date ({res.get('period')}, {len(res.get('result', {}))} tickers)")
            return
    cos = load("companies")
    tick = st["tickers"]
    quarters = []
    with tempfile.TemporaryDirectory() as tmp:
        for url in urls:
            p = download(url, Path(tmp) / "q.zip", timeout=600)
            with zipfile.ZipFile(p) as zf:
                period, acc_to_cik, names = own.pick_filings(own.read_tsv(zf, "SUBMISSION.tsv"), own.read_tsv(zf, "COVERPAGE.tsv"))
                agg, issuer = own.aggregate_by_cusip(own.read_tsv(zf, "INFOTABLE.tsv"), acc_to_cik)
            p.unlink()
            quarters.append({"period": period, "agg": agg, "issuer": issuer, "names": names, "url": url})
            log(f"13F: {period}: {len(agg)} CUSIPs from {len(set(acc_to_cik.values()))} managers")
    cur, prev = quarters
    mgr_names = {**prev["names"], **cur["names"]}
    # CUSIP -> ticker
    ftd = ftd_map(st)
    by_tkr = {}
    for cu in cur["agg"]:
        t = ftd.get(cu) or figi.get(cu)
        if t:
            by_tkr.setdefault(t, []).append(cu)
    issuer_by_name = {}
    for cu, nm in cur["issuer"].items():
        issuer_by_name.setdefault(own.norm_name(nm), []).append(cu)
    value = {cu: sum(v[1] for v in h.values()) for cu, h in cur["agg"].items()}
    out, unmapped = {}, set()
    for t, name, cik, _ex in tick:
        c = cos.get(str(cik), {})
        cands = by_tkr.get(t)
        how = "ticker"
        if not cands:
            cands, how = issuer_by_name.get(own.norm_name(c.get("name") or name), []), "name"
            if len(cands) > 1:
                unmapped.update(cu for cu in cands if cu not in figi)
        if not cands:
            continue
        cu = max(cands, key=lambda x: value.get(x, 0))
        tbl = own.holder_table(cur["agg"].get(cu, {}), prev["agg"].get(cu, {}), mgr_names, c.get("shares_out"), config.OWN_TOP_HOLDERS)
        out[t] = {"period": cur["period"], "prev_period": prev["period"], "cusip": cu, "match": how, "source_zip": cur["url"], **tbl}
    # big unmapped CUSIPs (>= $50M held) get an OpenFIGI lookup over the next runs
    mapped = {v["cusip"] for v in out.values()}
    unmapped.update(cu for cu, v in value.items() if v >= 5e7 and cu not in mapped and cu not in ftd and cu not in figi)
    save("own13f", {"urls": urls, "period": cur["period"], "built": TODAY.isoformat(), "result": out,
                    "unmapped": sorted(unmapped, key=lambda x: -value.get(x, 0))[:20000]})
    log(f"13F: holder tables for {len(out)} tickers; {len(unmapped)} CUSIPs queued for OpenFIGI")


# ---------------------------------------------------------------- phase: 13D/13G parties from EDGAR full-index (daily)
def quarters_back(n: int) -> list[tuple[int, int]]:
    y, q = TODAY.year, (TODAY.month - 1) // 3 + 1
    out = []
    for _ in range(n):
        out.append((y, q))
        q -= 1
        if q == 0:
            y, q = y - 1, 4
    return out


def phase_dg(st: dict) -> None:
    dg = load("dg")
    want = quarters_back(5)
    keys = [f"{y}Q{q}" for y, q in want]
    for (y, q), k in zip(want, keys):
        fresh = dg.get(k, {}).get("at") == TODAY.isoformat()
        if k in dg and (fresh or k not in keys[:2]):
            continue  # the current and previous quarter are refreshed daily; older ones are final
        base = f"https://www.sec.gov/Archives/edgar/full-index/{y}/QTR{q}/master"
        try:
            try:
                text = gzip.decompress(get(base + ".gz", timeout=300)).decode("latin-1")
            except Exception:  # noqa: BLE001
                text = get(base + ".idx", timeout=300).decode("latin-1")
        except Exception as e:  # noqa: BLE001
            log(f"  master {k}: {e}")
            continue
        rows = own.parse_master_idx(text, own.BENEFICIAL_FORMS)
        accs = {}
        for cik, name, form, date, acc in rows:
            a = accs.setdefault(acc, [form, date, []])
            a[2].append([cik, name])
        dg[k] = {"at": TODAY.isoformat(), "accs": accs}
        log(f"13D/G: {k}: {len(accs)} filings")
    save("dg", {k: v for k, v in dg.items() if k in keys})


# ---------------------------------------------------------------- phase: Form 4 (budgeted per run, newest first)
def phase_form4(st: dict) -> None:
    cos = load("companies")
    f4 = load("form4")
    cut = (TODAY - dt.timedelta(days=INSIDER_DAYS + 5)).isoformat()
    f4 = {a: v for a, v in f4.items() if (v[1] or "") >= cut}
    cand = {}
    for cik, c in cos.items():
        for acc, doc, date in c.get("f4", []):
            if acc not in f4 and acc not in cand:
                cand[acc] = (int(cik), doc, date)
    todo = sorted(cand.items(), key=lambda kv: kv[1][2], reverse=True)[:FORM4_BUDGET]
    log(f"form4: {len(f4)} cached, {len(cand)} new candidates, fetching {len(todo)}")
    stop_at = time.monotonic() + max(0, min(30, minutes_left() - 30)) * 60
    lock = threading.Lock()

    def fetch(item):
        acc, (cik, doc, date) = item
        if time.monotonic() > stop_at:
            return
        try:
            issuer, txs = own.parse_form4_full(get(own.raw_form4_url(str(cik), acc, doc), timeout=30, retries=3))
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}"
            rec = [issuer, date, url, [[t["owner"], t["role"], t["date"], t["code"], t["shares"], t["price"], t["ad"], t["after"]] for t in txs]]
        except Exception as e:  # noqa: BLE001
            rec = [None, date, None, []] if "404" in str(e) or "not well-formed" in str(e) or "syntax error" in str(e) else None
        if rec is not None:
            with lock:
                f4[acc] = rec

    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(fetch, todo))
    remaining = [d for a, (_, _, d) in cand.items() if a not in f4]
    st["form4_complete_since"] = (max(remaining) if remaining else cut)
    save("form4", f4)
    log(f"form4: {len(f4)} filings cached; complete for filings after {st['form4_complete_since']}")


# ---------------------------------------------------------------- phase: Exhibit 21 (budgeted)
def phase_ex21(st: dict) -> None:
    cos = load("companies")
    ex = load("ex21")
    live = {c["tenk"][0] for c in cos.values() if c.get("tenk")}
    ex = {a: v for a, v in ex.items() if a in live}
    todo = [(int(cik), c["tenk"]) for cik, c in cos.items() if c.get("tenk") and c["tenk"][0] not in ex][:EX21_BUDGET]
    stop_at = time.monotonic() + max(0, min(8, minutes_left() - 22)) * 60
    lock = threading.Lock()

    def fetch(item):
        cik, (acc, filed, _doc) = item
        if time.monotonic() > stop_at:
            return
        folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}"
        try:
            idx = jloads(get(f"{folder}/index.json", timeout=30, retries=2))
            names = [it["name"] for it in idx.get("directory", {}).get("item", [])]
            exn = next((n for n in names if re.search(r"ex-?21", n, re.I) and n.lower().endswith((".htm", ".html", ".txt"))), None)
            if not exn:
                rec = 0
            else:
                rows = own.parse_ex21(get(f"{folder}/{exn}", timeout=60, retries=2).decode("utf-8", "replace"))
                juris = {}
                for _, j in rows:
                    juris[j] = juris.get(j, 0) + 1
                rec = {"filed": filed, "url": f"{folder}/{exn}", "count": len(rows),
                       "by_jurisdiction": sorted(juris.items(), key=lambda x: -x[1])[:25], "rows": rows[:300]} if rows else 0
        except Exception:  # noqa: BLE001
            return
        with lock:
            ex[acc] = rec

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(fetch, todo))
    save("ex21", ex)
    log(f"ex21: {sum(1 for v in ex.values() if v)} subsidiary lists, {len(live) - len(ex)} 10-Ks not yet checked")


# ---------------------------------------------------------------- phase: SPLC from Financial Statement & Notes data sets (monthly)
def fsn_months() -> list[str]:
    out, d = [], TODAY.replace(day=1)
    for _ in range(13):
        d = (d - dt.timedelta(days=1)).replace(day=1)
        out.append(f"{d:%Y_%m}")
    return out  # newest first


def phase_splc(st: dict) -> None:
    sp = load("splc")
    done, by_cik = set(sp.get("done", [])), sp.get("by_cik", {})
    months = [m for m in fsn_months() if m not in done]
    n = 0
    for m in months:
        if n >= FSN_MONTHS_PER_RUN or minutes_left() < 25:
            break
        url = f"https://www.sec.gov/files/dera/data/financial-statement-notes-data-sets/{m}_notes.zip"
        with tempfile.TemporaryDirectory() as tmp:
            try:
                p = download(url, Path(tmp) / "n.zip", timeout=1200)
            except Exception as e:  # noqa: BLE001
                log(f"  notes {m}: {e}")  # not published yet (or rolled into a quarterly file); retried next run
                continue
            with zipfile.ZipFile(p) as zf:
                found = sc.fsn_concentration(zf)
        for adsh, f in found.items():
            k = str(f["cik"])
            cur = by_cik.get(k)
            annual = f["form"].startswith(ANNUAL)
            better = cur is None or (annual and not cur["annual"]) or (annual == cur["annual"] and (f["filed"] or "") > (cur["filed"] or ""))
            if better:
                by_cik[k] = {"adsh": adsh, "form": f["form"], "filed": f["filed"], "period": f["period"], "annual": annual, "links": f["links"]}
        done.add(m)
        n += 1
        log(f"splc: {m}: {len(found)} filings with concentration facts")
    keep = set(fsn_months())
    cutoff = (TODAY - dt.timedelta(days=500)).isoformat()
    by_cik = {k: v for k, v in by_cik.items() if (v.get("filed") or "") >= cutoff}
    save("splc", {"done": sorted(m for m in done if m in keep), "by_cik": by_cik})
    st["splc_months"] = sorted(m for m in done if m in keep)
    log(f"splc: {len(by_cik)} companies with tagged customer/supplier concentration; months done {len(st['splc_months'])}/13")


# ---------------------------------------------------------------- emit
def lastA(fin, k, back=1):
    a = (fin.get(k) or {}).get("annual") or []
    return a[-back] if len(a) >= back else None


def comp_row(t: str, c: dict) -> list:
    fin = c.get("financials") or {}
    rev, rev0 = lastA(fin, "revenue"), lastA(fin, "revenue", 2)
    g = lambda k: (lastA(fin, k) or [None, None])[1]  # noqa: E731
    R = rev[1] if rev else None
    oi, ni, cfo, cx, debt, eq, cash = (g(k) for k in ("operating_income", "net_income", "cfo", "capex", "lt_debt", "equity", "cash"))
    pct = lambda a: round(a / R * 100, 2) if a is not None and R else None  # noqa: E731
    return [t, c.get("name"), rev[0] if rev else None, R,
            round((R / rev0[1] - 1) * 100, 2) if rev and rev0 and rev0[1] else None,
            pct(oi), pct(ni), pct(cfo - cx) if cfo is not None and cx is not None else None,
            round(debt / eq, 3) if debt is not None and eq and eq > 0 else None,
            cash - debt if cash is not None and debt is not None else None, g("eps_diluted")]


def phase_emit(st: dict) -> dict:
    cos = load("companies")
    if not cos:
        raise RuntimeError("no company state yet")
    tick = st["tickers"]
    primary = {}
    for t, _n, cik, _e in tick:
        primary.setdefault(cik, t)
    uni = set(primary)
    # 13F
    inst = load("own13f").get("result", {})
    # Form 4 by issuer
    ins_by = {}
    for acc, (issuer, _filed, url, txs) in load("form4").items():
        if issuer in uni and txs:
            ins_by.setdefault(issuer, []).extend(
                {"owner": o, "role": r, "date": d, "code": cd, "shares": s, "price": p, "ad": ad, "after": af, "url": url}
                for o, r, d, cd, s, p, ad, af in txs)
    # 13D/G by subject
    dg = load("dg")
    cut_dg = (TODAY - dt.timedelta(days=DG_DAYS)).isoformat()
    accs = {a: v for q in dg.values() for a, v in q.get("accs", {}).items() if v[1] >= cut_dg}
    freq = {}
    for form, date, parties in accs.values():
        for cik, _ in parties:
            freq[cik] = freq.get(cik, 0) + 1
    dg_by = {}
    for acc, (form, date, parties) in accs.items():
        subj = own.dg_subject(parties, uni, freq)
        if subj is None:
            continue
        holders = [n for c, n in parties if c != subj]
        dg_by.setdefault(subj, []).append({"form": form, "filed": date, "holder": "; ".join(dict.fromkeys(holders)) or None,
                                           "url": f"https://www.sec.gov/Archives/edgar/data/{subj}/{acc.replace('-', '')}/{acc}-index.htm"})
    ex21 = load("ex21")
    # SPLC graph
    sp = load("splc").get("by_cik", {})
    names = {}
    for cik in sorted(uni, key=lambda c: c):
        c = cos.get(str(cik))
        if c and c.get("name"):
            names.setdefault(own.norm_name(c["name"]), primary[cik])
    for t, n, cik, _e in tick:
        names.setdefault(own.norm_name(n), primary[cik])
    nidx = sc.NameIndex(names)
    t2cik = {t: cik for t, _n, cik, _e in tick}
    splc_by, reverse = {}, {}
    for k, f in sp.items():
        cik = int(k)
        if cik not in uni:
            continue
        me = primary[cik]
        e = {"name": (cos.get(k) or {}).get("name") or f.get("name"), "customers": [], "suppliers": [], "reverse": [],
             "filing": {"acc": f["adsh"], "filed": f["filed"], "form": f["form"],
                        "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{f['adsh'].replace('-', '')}/"}}
        for l in f["links"]:
            tk = None if l["anonymized"] else nidx.match(l["name"])
            if tk == me:
                tk = None
            row = {**l, "ticker": tk}
            (e["suppliers"] if l["rel"] == "supplier" else e["customers"]).append(row)
            if tk and l["rel"] == "customer":
                reverse.setdefault(t2cik.get(tk), []).append({"supplier": e["name"], "ticker": me, "cik": f"{cik:010d}", "pct": l["pct"],
                                                              "basis": l["basis"], "end": l["end"], "label": l["name"], "filed": f["filed"],
                                                              "url": e["filing"]["url"]})
        splc_by[cik] = e
    # write
    tmp_out = OUT.parent / (OUT.name + ".new")
    if tmp_out.exists():
        shutil.rmtree(tmp_out)
    (tmp_out / "co").mkdir(parents=True)
    (tmp_out / "comp").mkdir()
    cov4 = st.get("form4_complete_since")
    comp = {}
    wire, cut_w = [], (TODAY - dt.timedelta(days=14)).isoformat()
    n_files = 0
    index = []
    for t, tname, cik, exch in tick:
        c = cos.get(str(cik))
        if not c:
            index.append([t, tname, cik, exch, None])
            continue
        index.append([t, c.get("name") or tname, cik, exch, c.get("sic")])
        co = {k: v for k, v in c.items() if k not in ("f4", "tenk")}
        co["ticker"] = t
        co.setdefault("financials", {})
        txs = sorted(ins_by.get(cik, []), key=lambda x: x["date"], reverse=True)
        tenk = c.get("tenk")
        ex = ex21.get(tenk[0]) if tenk else None
        o = {"name": c.get("name"), "cik": c["cik"], "shares_out": c.get("shares_out"), "inst": inst.get(t),
             "insiders": {"summary": own.insider_summary(txs, INSIDER_DAYS, TODAY), "rows": txs[:80], "since": cov4},
             "beneficial": sorted(dg_by.get(cik, []), key=lambda b: b["filed"], reverse=True)[:config.OWN_MAX_13DG],
             "ex21": ex or None, "gleif": None, "universe": True}
        s = splc_by.get(cik)
        if s:
            s = {**s, "reverse": sorted(reverse.get(cik, []), key=lambda r: -(r["pct"] or 0)), "method": "graph"}
        elif reverse.get(cik):
            s = {"name": c.get("name"), "customers": [], "suppliers": [], "filing": None, "method": "graph",
                 "reverse": sorted(reverse[cik], key=lambda r: -(r["pct"] or 0))}
        else:
            s = {"name": c.get("name"), "customers": [], "suppliers": [], "reverse": [], "filing": None, "method": "graph", "none": True}
        (tmp_out / "co" / f"{t}.json").write_text(json.dumps({"t": t, "co": co, "own": o, "splc": s, "built": now_iso()},
                                                             separators=(",", ":"), ensure_ascii=False))
        n_files += 1
        if primary.get(cik) == t and c.get("sic") and c.get("financials"):
            comp.setdefault(c["sic"], {"sic_desc": c.get("sic_desc"), "rows": []})["rows"].append(comp_row(t, c))
        if primary.get(cik) == t:
            for x in txs:
                if x["date"] >= cut_w and x["code"] in ("P", "S") and (x["shares"] or 0) * (x["price"] or 0) >= 100000:
                    wire.append({"t": t, "date": x["date"], "kind": "insider", "code": x["code"], "who": x["owner"], "role": x["role"],
                                 "shares": x["shares"], "price": x["price"], "ad": x["ad"], "url": x["url"]})
            for b in o["beneficial"]:
                if b["filed"] >= cut_w:
                    wire.append({"t": t, "date": b["filed"], "kind": "5pct", "code": b["form"].replace("SCHEDULE ", "SC "),
                                 "who": b["holder"] or "View filing", "url": b["url"]})
    for sic, v in comp.items():
        (tmp_out / "comp" / f"{sic}.json").write_text(json.dumps({"sic": sic, **v}, separators=(",", ":"), ensure_ascii=False))
    wire.sort(key=lambda r: r["date"], reverse=True)
    (tmp_out / "wire.json").write_text(json.dumps({"updated": now_iso(), "since": cut_w, "form4_complete_since": cov4, "rows": wire[:800]},
                                                  separators=(",", ":"), ensure_ascii=False))
    (tmp_out / "tickers.json").write_text(json.dumps({"updated": now_iso(), "fields": ["ticker", "name", "cik", "exchange", "sic"], "rows": index},
                                                     separators=(",", ":"), ensure_ascii=False))
    stats = {"tickers": len(tick), "files": n_files, "with_financials": sum(1 for c in cos.values() if c.get("financials")),
             "with_13f": len(inst), "with_insiders": len(ins_by), "with_13dg": len(dg_by), "with_splc": len(splc_by),
             "bulk_date": st.get("bulk_date"), "form4_complete_since": cov4, "splc_months": len(st.get("splc_months", [])),
             "13f_period": load("own13f").get("period"), "ex21": sum(1 for v in ex21.values() if v)}
    (tmp_out / "meta.json").write_text(json.dumps({"updated": now_iso(), **stats}, separators=(",", ":")))
    if OUT.exists():
        shutil.rmtree(OUT)
    tmp_out.replace(OUT)
    log(f"emit: {n_files} ticker files, {len(comp)} industries, {len(wire)} wire rows")
    return stats


# ---------------------------------------------------------------- main
PHASES = [("tickers", phase_tickers, True), ("bulk", phase_bulk, True), ("13f", phase_13f, False), ("dg", phase_dg, False),
          ("form4", phase_form4, False), ("splc", phase_splc, False), ("ex21", phase_ex21, False)]


def update_site_meta(ok: bool, msg: str) -> None:
    p = ROOT / "data" / "meta.json"
    try:
        meta = json.loads(p.read_text()) if p.exists() else {"sources": {}}
        prev = meta.setdefault("sources", {}).get("universe", {})
        meta["sources"]["universe"] = {"ok": ok, "at": now_iso(), "msg": msg[:300],
                                       **({} if ok else {"last_ok": prev.get("at") if prev.get("ok") else prev.get("last_ok")})}
        p.write_text(json.dumps(meta, separators=(",", ":"), ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        log(f"meta update failed: {e}")


def main() -> int:
    only = set(filter(None, os.environ.get("UNIVERSE_ONLY", "").split(",")))
    st = load("state")
    errors = []
    for name, fn, required in PHASES:
        if only and name not in only and name != "tickers":
            continue
        if minutes_left() < 6:
            errors.append(f"{name}: skipped (time)")
            continue
        try:
            fn(st)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            errors.append(f"{name}: {e}")
            if required and name != "tickers" and not (STATE / "companies.json.gz").exists():
                break
            if name == "tickers" and not st.get("tickers"):
                break
        save("state", st)
    try:
        stats = phase_emit(st)
        msg = (f"{stats['files']} tickers · financials {stats['with_financials']} · 13F {stats['with_13f']} · insiders {stats['with_insiders']}"
               f" · SPLC {stats['with_splc']} ({stats['splc_months']}/13 months)") + (f" · issues: {'; '.join(errors)}" if errors else "")
        update_site_meta(True, msg)
        log("done:", msg)
        return 0
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        update_site_meta(False, f"{e}; {'; '.join(errors)}")
        return 0  # never block the rest of the site deploy


if __name__ == "__main__":
    sys.exit(main())
