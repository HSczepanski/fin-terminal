"""End-to-end universe build against mocked SEC bulk files (no network)."""
import datetime as dt
import gzip
import io
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("SEC_USER_AGENT", "Test test@example.com")
import ownership as own  # noqa: E402
import supplychain as sc  # noqa: E402
import test_ownership_splc as T  # noqa: E402
import universe as U  # noqa: E402

TODAY = dt.date.today()
D = lambda n: (TODAY - dt.timedelta(days=n)).isoformat()  # noqa: E731
Q = f"{TODAY.year}/QTR{(TODAY.month - 1) // 3 + 1}"

TICKERS = {"fields": ["cik", "name", "ticker", "exchange"], "data": [
    [37996, "FORD MOTOR CO", "F", "NYSE"], [104169, "Walmart Inc.", "WMT", "NYSE"], [1364742, "BlackRock, Inc.", "BLK", "NYSE"],
    [900, "Acme Parts Inc", "ACMP", "Nasdaq"], [1652044, "Alphabet Inc.", "GOOGL", "Nasdaq"], [1652044, "Alphabet Inc.", "GOOG", "Nasdaq"],
    [901, "Target Hospitality Corp.", "TH", "Nasdaq"]]}


def subm(name, sic, rows):
    keys = ["form", "accessionNumber", "filingDate", "primaryDocument", "reportDate", "primaryDocDescription", "items"]
    rec = {k: [] for k in keys}
    for form, acc, date, doc in rows:
        for k, v in zip(keys, [form, acc, date, doc, "", "", ""]):
            rec[k].append(v)
    return {"name": name, "sic": sic, "sicDescription": "Motor Vehicles", "exchanges": ["NYSE"], "fiscalYearEnd": "1231",
            "stateOfIncorporation": "DE", "filings": {"recent": rec}}


SUBS = {
    37996: subm("FORD MOTOR CO", "3711", [("4", "0000037996-26-000101", D(3), "xslF345X05/wk-form4.xml"),
                                          ("4", "0000037996-26-000099", D(200), "xslF345X05/old.xml"),
                                          ("10-K", "0000037996-26-000010", D(250), "f-20251231.htm"),
                                          ("8-K", "0000037996-26-000050", D(20), "f8k.htm")]),
    104169: subm("Walmart Inc.", "5331", [("10-K", "0000104169-26-000011", D(240), "wmt.htm")]),
    1364742: subm("BlackRock, Inc.", "6211", [("4", "0000037996-26-000101", D(3), "xslF345X05/wk-form4.xml")]),  # same Form 4 under a second CIK
    900: subm("Acme Parts Inc", "3714", [("10-K", "0000000900-26-000001", D(100), "acmp.htm")]),
    1652044: subm("Alphabet Inc.", "7370", []),
    901: subm("Target Hospitality Corp.", "7011", []),
}


def facts(rev_vals):
    usd = [{"start": f"{y}-01-01", "end": f"{y}-12-31", "val": v, "fy": y, "fp": "FY", "form": "10-K", "filed": f"{y + 1}-02-05", "accn": f"a{y}"}
           for y, v in rev_vals]
    return {"facts": {"us-gaap": {"Revenues": {"units": {"USD": usd}}, "NetIncomeLoss": {"units": {"USD": [dict(u, val=u["val"] / 20) for u in usd]}}},
                      "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [{"end": D(30), "val": 4_000_000_000, "accn": "x"}]}}}}}


def zbytes(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, v in files.items():
            z.writestr(n, v if isinstance(v, (bytes, str)) else json.dumps(v))
    return b.getvalue()


FORM4 = T.FORM4.replace(b"0000320193", b"0000037996").replace(b"2026-11-02", D(4).encode()).replace(b"2026-11-03", D(3).encode())
MASTER = "\n".join(["Description: Master Index", "", "CIK|Company Name|Form Type|Date Filed|Filename", "-" * 80,
                    f"37996|FORD MOTOR CO|SCHEDULE 13G/A|{D(5)}|edgar/data/37996/0000102909-26-000001.txt",
                    f"102909|VANGUARD GROUP INC|SCHEDULE 13G/A|{D(5)}|edgar/data/102909/0000102909-26-000001.txt",
                    f"37996|FORD MOTOR CO|SCHEDULE 13G|{D(40)}|edgar/data/37996/0001364742-26-000005.txt",
                    f"1364742|BlackRock, Inc.|SCHEDULE 13G|{D(40)}|edgar/data/1364742/0001364742-26-000005.txt",
                    f"104169|Walmart Inc.|SCHEDULE 13G|{D(41)}|edgar/data/104169/0001364742-26-000006.txt",
                    f"1364742|BlackRock, Inc.|SCHEDULE 13G|{D(41)}|edgar/data/1364742/0001364742-26-000006.txt",
                    f"900|Acme Parts Inc|SCHEDULE 13G|{D(42)}|edgar/data/900/0001364742-26-000007.txt",
                    f"1364742|BlackRock, Inc.|SCHEDULE 13G|{D(42)}|edgar/data/1364742/0001364742-26-000007.txt",
                    f"37996|FORD MOTOR CO|4|{D(3)}|edgar/data/37996/0000037996-26-000101.txt"]) + "\n"
FTD = "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE\n20261101|345370860|F|1200|FORD MOTOR CO|11.2\n20261101|931142103|WMT|10|WALMART INC|99\nTrailer record count 2\n"
EX21 = b"<table><tr><td>Name</td><td>Jurisdiction</td></tr><tr><td>Ford Motor Credit Company LLC</td><td>Delaware</td></tr><tr><td>Ford-Werke GmbH</td><td>Germany</td></tr></table>"


def fsn_zip():
    sub = "adsh\tcik\tname\tsic\tform\tperiod\tfy\tfp\tfiled\n" \
          f"0000000900-26-000001\t900\tACME PARTS INC\t3714\t10-K\t20251231\t2025\tFY\t{D(100).replace('-', '')}\n" \
          f"0000104169-26-000011\t104169\tWALMART INC.\t5331\t10-K\t20260131\t2025\tFY\t{D(240).replace('-', '')}\n"
    num = "adsh\ttag\tversion\tddate\tqtrs\tuom\tdimh\tiprx\tvalue\tfootnote\tfootlen\tdimn\tcoreg\tdurp\tdatp\tdcml\n" \
          "0000000900-26-000001\tConcentrationRiskPercentage1\tus-gaap/2025\t20251231\t4\tpure\t0xaa\t0\t0.22\t\t0\t3\t\t0\t0\t2\n" \
          "0000000900-26-000001\tConcentrationRiskPercentage1\tus-gaap/2025\t20241231\t4\tpure\t0xaa\t0\t0.19\t\t0\t3\t\t0\t0\t2\n" \
          "0000000900-26-000001\tConcentrationRiskPercentage1\tus-gaap/2025\t20251231\t4\tpure\t0xbb\t0\t0.11\t\t0\t3\t\t0\t0\t2\n" \
          "0000000900-26-000001\tConcentrationRiskPercentage1\tus-gaap/2025\t20251231\t4\tpure\t0xcc\t0\t0.13\t\t0\t3\t\t0\t0\t2\n" \
          "0000000900-26-000001\tRevenues\tus-gaap/2025\t20251231\t4\tUSD\t0x00\t0\t1000\t\t0\t0\t\t0\t0\t-3\n" \
          "0000104169-26-000011\tConcentrationRiskPercentage1\tus-gaap/2025\t20260131\t4\tpure\t0xdd\t0\t0.05\t\t0\t3\t\t0\t0\t2\n"
    dim = "dimhash\tsegments\tsegt\n" \
          "0xaa\tConcentrationRiskByBenchmark=RevenueFromContractWithCustomerProductAndService;ConcentrationRiskByType=CustomerConcentrationRisk;MajorCustomers=FordMotorCompany;\t0\n" \
          "0xbb\tConcentrationRiskByBenchmark=RevenueFromContractWithCustomerProductAndService;ConcentrationRiskByType=CustomerConcentrationRisk;MajorCustomers=CustomerB;\t0\n" \
          "0xcc\tConcentrationRiskByBenchmark=RevenueFromContractWithCustomerProductAndService;ConcentrationRiskByType=CustomerConcentrationRisk;MajorCustomers=TargetCorporation;\t0\n" \
          "0xdd\tConcentrationRiskByBenchmarkAxis=us-gaap:CostOfGoodsTotalMember;ConcentrationRiskByTypeAxis=us-gaap:SupplierConcentrationRiskMember;srt:MajorCustomersAxis=wmt:AcmePartsIncMember;\t0\n"
    return zbytes({"sub.tsv": sub, "num.tsv": num, "dim.tsv": dim, "tag.tsv": "tag\n"})


def router(url):
    if url.endswith("company_tickers_exchange.json"):
        return json.dumps(TICKERS).encode()
    if url.endswith("submissions.zip"):
        return zbytes({f"CIK{c:010d}.json": s for c, s in SUBS.items()})
    if url.endswith("companyfacts.zip"):
        return zbytes({"CIK0000037996.json": facts([(2023, 176e9), (2024, 185e9), (2025, 190e9)]),
                       "CIK0000104169.json": facts([(2024, 648e9), (2025, 681e9)]), "CIK0000000900.json": facts([(2025, 1e9)])})
    if url.endswith("form-13f"):
        return b'<a href="/f/01sep2026-30nov2026_form13f.zip">a</a><a href="/f/01jun2026-31aug2026_form13f.zip">b</a>'
    if url.endswith("_form13f.zip"):
        cur = "01sep2026" in url
        subs = [{"ACCESSION_NUMBER": "n1", "FILING_DATE": "10-NOV-2026", "SUBMISSIONTYPE": "13F-HR", "CIK": "102909", "PERIODOFREPORT": "30-SEP-2026" if cur else "30-JUN-2026"},
                {"ACCESSION_NUMBER": "n2", "FILING_DATE": "11-NOV-2026", "SUBMISSIONTYPE": "13F-HR", "CIK": "1364742", "PERIODOFREPORT": "30-SEP-2026" if cur else "30-JUN-2026"}]
        covers = [{"ACCESSION_NUMBER": "n1", "ISAMENDMENT": "N", "FILINGMANAGER_NAME": "Vanguard Group Inc"},
                  {"ACCESSION_NUMBER": "n2", "ISAMENDMENT": "N", "FILINGMANAGER_NAME": "BlackRock, Inc."}]
        infos = [{"ACCESSION_NUMBER": "n1", "NAMEOFISSUER": "FORD MTR CO DEL", "CUSIP": "345370860", "VALUE": 4_000_000_000, "SSHPRNAMT": 380_000_000 if cur else 370_000_000, "SSHPRNAMTTYPE": "SH"},
                 {"ACCESSION_NUMBER": "n2", "NAMEOFISSUER": "FORD MTR CO DEL", "CUSIP": "345370860", "VALUE": 3_000_000_000, "SSHPRNAMT": 290_000_000, "SSHPRNAMTTYPE": "SH"},
                 {"ACCESSION_NUMBER": "n1", "NAMEOFISSUER": "ACME PARTS INC", "CUSIP": "00000AAA1", "VALUE": 90_000_000, "SSHPRNAMT": 1_000_000, "SSHPRNAMTTYPE": "SH"},
                 {"ACCESSION_NUMBER": "n1", "NAMEOFISSUER": "FORD MTR CO DEL", "CUSIP": "345370860", "VALUE": 1, "SSHPRNAMT": 5, "SSHPRNAMTTYPE": "SH", "PUTCALL": "Call"}]
        return T.make_zip(subs, covers, infos)
    if "cnsfails" in url:
        if f"cnsfails{(TODAY.replace(day=1) - dt.timedelta(days=1)):%Y%m}a" in url:
            return zbytes({"cnsfails": FTD})
        raise RuntimeError("GET x failed: HTTP Error 404: Not Found")
    if "openfigi" in url:
        return json.dumps([{"data": [{"ticker": "ACMP"}]}]).encode()
    if url.endswith(f"{Q}/master.gz"):
        return gzip.compress(MASTER.encode())
    if "full-index" in url:
        raise RuntimeError("GET x failed: HTTP Error 404: Not Found")
    if url.endswith("/wk-form4.xml"):
        return FORM4
    if url.endswith("000003799626000010/index.json"):
        return json.dumps({"directory": {"item": [{"name": "f-20251231.htm"}, {"name": "f-ex21.htm"}]}}).encode()
    if url.endswith("f-ex21.htm"):
        return EX21
    if url.endswith("/index.json"):
        return json.dumps({"directory": {"item": []}}).encode()
    if "_notes.zip" in url:
        if f"{(TODAY.replace(day=1) - dt.timedelta(days=1)):%Y_%m}_notes" in url:
            return fsn_zip()
        raise RuntimeError("GET x failed: HTTP Error 404: Not Found")
    raise RuntimeError(f"unmocked {url}")


def test_parsers():
    assert own.parse_master_idx(MASTER, own.BENEFICIAL_FORMS)[0] == (37996, "FORD MOTOR CO", "SCHEDULE 13G/A", D(5), "0000102909-26-000001")
    assert own.parse_ftd(FTD) == {"345370860": "F", "931142103": "WMT"}
    assert own.parse_form4_full(FORM4)[0] == 37996
    assert sc.parse_segments("srt:MajorCustomersAxis=wmt:AcmePartsIncMember;X=Y;") == {"MajorCustomersAxis": "AcmePartsIncMember", "XAxis": "Y"}
    ix = sc.NameIndex({"TARGET": "TGT", "WALMART": "WMT", "FORDMOTOR": "F"})
    assert ix.match("Walmart Stores") == "WMT" and ix.match("Ford Motor Company") == "F"
    assert ix.match("Target Hospitality") is None and ix.match("Target Corporation") == "TGT"
    assert own.dg_subject([[37996, "F"], [1364742, "BLK"]], {37996, 1364742}, {37996: 2, 1364742: 3}) == 37996


def test_universe_end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        U.STATE, U.OUT = tmp / "state", tmp / "out" / "u"
        (tmp / "out").mkdir()
        U.MIN_TICKERS, U.MIN_COMPANIES = 3, 3
        U.SEC_LIMIT = U.Limiter(10000)
        U.get = lambda url, **kw: router(url)

        def dl(url, dest, **kw):
            Path(dest).write_bytes(router(url))
            return dest
        U.download = dl
        U.ROOT = tmp
        (tmp / "data").mkdir()
        (tmp / "data" / "meta.json").write_text('{"sources":{}}')
        assert U.main() == 0
        meta = json.loads((tmp / "data" / "meta.json").read_text())["sources"]["universe"]
        assert meta["ok"], meta
        f = json.loads((U.OUT / "co" / "F.json").read_text())
        assert f["co"]["name"] == "FORD MOTOR CO" and f["co"]["financials"]["revenue"]["annual"][-1][1] == 190e9
        assert f["co"]["shares_out"] == 4e9 and len(f["co"]["filings"]) == 2
        o = f["own"]
        assert o["inst"]["holders"] == 2 and o["inst"]["top"][0][0] == "Vanguard Group Inc" and o["inst"]["top"][0][5] == 10_000_000
        assert o["inst"]["match"] == "ticker" and round(o["inst"]["inst_pct_out"], 1) == 16.8
        rows = o["insiders"]["rows"]
        assert len(rows) == 2 and {r["code"] for r in rows} == {"P", "S"}, rows  # one Form 4 listed under two CIKs, fetched once
        holders = {b["holder"] for b in o["beneficial"]}
        assert holders == {"VANGUARD GROUP INC", "BlackRock, Inc."}, holders
        assert o["ex21"]["count"] == 2
        s = f["splc"]
        assert s["reverse"][0]["ticker"] == "ACMP" and s["reverse"][0]["pct"] == 22.0, s
        a = json.loads((U.OUT / "co" / "ACMP.json").read_text())["splc"]
        cust = {c["name"]: c for c in a["customers"]}
        assert cust["Ford Motor Company"]["ticker"] == "F" and cust["Customer B"]["anonymized"] and cust["Target Corporation"]["ticker"] is None
        w = json.loads((U.OUT / "co" / "WMT.json").read_text())["splc"]
        assert w["suppliers"][0]["ticker"] == "ACMP" and w["suppliers"][0]["basis"] == "purchases"
        assert json.loads((U.OUT / "co" / "ACMP.json").read_text())["own"]["inst"]["match"] == "name"
        assert (U.OUT / "co" / "GOOG.json").exists() and (U.OUT / "co" / "GOOGL.json").exists()
        comp = json.loads((U.OUT / "comp" / "3711.json").read_text())
        assert comp["rows"][0][0] == "F" and round(comp["rows"][0][4], 2) == 2.70
        wire = json.loads((U.OUT / "wire.json").read_text())["rows"]
        assert any(r["kind"] == "5pct" and r["t"] == "F" for r in wire)
        idx = json.loads((U.OUT / "tickers.json").read_text())
        assert ["F", "FORD MOTOR CO", 37996, "NYSE", "3711"] in idx["rows"]
        # second run: everything cached, nothing re-fetched that needn't be
        calls = []
        U.get = lambda url, **kw: (calls.append(url), router(url))[1]
        assert U.main() == 0
        assert not any("wk-form4" in c or "ex21" in c or "_notes" in c for c in calls), calls
        assert json.loads((U.OUT / "co" / "F.json").read_text())["own"]["insiders"]["rows"]



def test_companyfacts_fallback():
    """The SEC sometimes refuses companyfacts.zip (403); financials then come from the per-company API."""
    def r2(url):
        if url.endswith("companyfacts.zip"):
            raise RuntimeError("download x failed: HTTP Error 403: Forbidden")
        if "api/xbrl/companyfacts/CIK0000037996" in url:
            return json.dumps(facts([(2024, 185e9), (2025, 190e9)])).encode()
        if "api/xbrl/companyfacts/" in url:
            raise RuntimeError("GET x failed: HTTP Error 404: Not Found")
        return router(url)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        U.STATE, U.OUT, U.ROOT = tmp / "state", tmp / "out" / "u", tmp
        (tmp / "out").mkdir()
        (tmp / "data").mkdir()
        U.MIN_TICKERS, U.MIN_COMPANIES = 3, 3
        U.SEC_LIMIT = U.Limiter(10000)
        U.get = lambda url, **kw: r2(url)

        def dl(url, dest, **kw):
            Path(dest).write_bytes(r2(url))
            return dest
        U.download = dl
        real_sleep = U.time.sleep
        U.time.sleep = lambda s: None
        try:
            assert U.main() == 0
        finally:
            U.time.sleep = real_sleep
        f = json.loads((U.OUT / "co" / "F.json").read_text())
        assert f["co"]["financials"]["revenue"]["annual"][-1][1] == 190e9
        assert json.loads((U.OUT / "co" / "WMT.json").read_text())["co"]["financials"] == {}
        assert (U.OUT / "comp" / "3711.json").exists()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
