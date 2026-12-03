"""Run run_ownership() and run_splc() end to end against mocked SEC / GLEIF / OpenFIGI responses."""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_data as fd  # noqa: E402
import test_ownership_splc as T  # noqa: E402

SUBM = {"filings": {"recent": {
    "form": ["4", "SC 13G/A", "10-K", "4", "8-K"],
    "accessionNumber": ["0000000001-26-000001", "0000000002-26-000002", "0000000003-26-000003", "0000000004-26-000004", "x"],
    "filingDate": ["2026-11-05", "2026-10-01", "2026-10-31", "2026-09-01", "2026-11-01"],
    "primaryDocument": ["xslF345X05/form4.xml", "sc13ga.htm", "acme-20260927.htm", "xslF345X05/form4b.xml", "a.htm"]}}}
SUP_SUBM = {"filings": {"recent": {"form": ["10-K"], "accessionNumber": ["0000000009-26-000009"], "filingDate": ["2026-03-01"], "primaryDocument": ["sup.htm"]}}}
SUP_INST = T.INST.replace(b"abc:WalmartIncMember", b"abc:AcmeCorpMember")


def fake(url, **kw):
    if url.endswith("form-13f"):
        return b'<a href="/f/01sep2026-30nov2026_form13f.zip">a</a><a href="/f/01jun2026-31aug2026_form13f.zip">b</a>'
    if url.endswith("_form13f.zip"):
        cik_rows = [{"ACCESSION_NUMBER": "n1", "FILING_DATE": "10-NOV-2026", "SUBMISSIONTYPE": "13F-HR", "CIK": "77", "PERIODOFREPORT": "30-SEP-2026"}]
        return T.make_zip(cik_rows, [{"ACCESSION_NUMBER": "n1", "ISAMENDMENT": "N", "FILINGMANAGER_NAME": "BlackRock Inc"}],
                          [{"ACCESSION_NUMBER": "n1", "NAMEOFISSUER": "ACME CORP", "CUSIP": "000000AA1", "VALUE": 900, "SSHPRNAMT": 30, "SSHPRNAMTTYPE": "SH"}])
    if "submissions/CIK0000000099" in url:
        return json.dumps(SUBM).encode()
    if "submissions/CIK0000000055" in url:
        return json.dumps(SUP_SUBM).encode()
    if url.endswith("form4.xml") or url.endswith("form4b.xml"):
        return T.FORM4
    if url.endswith("0000000002-26-000002.txt"):
        return b"FILED BY:\n\tCOMPANY DATA:\n\t\tCOMPANY CONFORMED NAME:\t\tSTATE STREET CORP\n"
    if url.endswith("/index.json"):
        if "000000000326000003" in url:
            return json.dumps({"directory": {"item": [{"name": "acme-20260927_htm.xml"}, {"name": "acme-20260927_lab.xml"}, {"name": "ex21.htm"}]}}).encode()
        return json.dumps({"directory": {"item": [{"name": "sup-20251231_htm.xml"}, {"name": "sup-20251231_lab.xml"}]}}).encode()
    if url.endswith("ex21.htm"):
        return b"<table><tr><td>Acme Ireland Ltd</td><td>Ireland</td></tr><tr><td>Acme GmbH</td><td>Germany</td></tr></table>"
    if url.endswith("acme-20260927_htm.xml"):
        return T.INST
    if url.endswith("sup-20251231_htm.xml"):
        return SUP_INST
    if url.endswith("_lab.xml"):
        return T.LAB
    if "efts.sec.gov" in url:
        return json.dumps({"hits": {"hits": [{"_source": {"ciks": ["0000000099"], "adsh": "z", "display_names": ["ACME CORP (ACME) (CIK 0000000099)"]}},
                                             {"_source": {"ciks": ["0000000055"], "adsh": "0000000009-26-000009", "display_names": ["Supplier Co  (SUPC)  (CIK 0000000055)"], "file_date": "2026-03-01"}}]}}).encode()
    if url.endswith("company_tickers.json"):
        return json.dumps({"0": {"cik_str": 99, "ticker": "ACME", "title": "Acme Corp"}, "1": {"cik_str": 5, "ticker": "WMT", "title": "Walmart Inc."}}).encode()
    if "api.gleif.org" in url:
        if "ultimate-children" in url:
            return json.dumps({"data": [{"id": "K1", "attributes": {"entity": {"legalName": {"name": "Acme Ireland Ltd"}, "legalAddress": {"country": "IE"}}}}],
                               "meta": {"pagination": {"total": 1, "lastPage": 1}}}).encode()
        if "ultimate-parent" in url:
            raise RuntimeError("404")
        return json.dumps({"data": [{"id": "LEIACME", "attributes": {"entity": {"legalName": {"name": "ACME CORP"}, "jurisdiction": "US-DE"}, "registration": {"status": "ISSUED"}}}]}).encode()
    raise AssertionError("unexpected URL " + url)


def test_e2e():
    d = Path(tempfile.mkdtemp())
    fd.DATA = d
    fd.http_get = fake
    fd.openfigi_tickers = lambda c: {"000000AA1": "ACME"}
    fd.time.sleep = lambda s: None
    os.environ["SEC_USER_AGENT"] = "Test test@example.com"
    (d / "filings.json").write_text(json.dumps({"companies": [{"ticker": "ACME", "name": "Acme Corp", "cik": "0000000099", "shares_out": 300}]}))
    print(fd.run_ownership())
    o = json.loads((d / "ownership.json").read_text())["companies"]["ACME"]
    assert o["inst"]["holders"] == 1 and o["inst"]["top"][0][0] == "BlackRock Inc" and o["inst"]["inst_pct_out"] == 10.0
    assert len(o["insiders"]["rows"]) == 4 and o["insiders"]["rows"][0]["owner"] == "Doe Jane"
    assert o["beneficial"][0]["holder"] == "STATE STREET CORP"
    assert o["ex21"]["count"] == 2 and o["gleif"]["lei"] == "LEIACME" and o["gleif"]["children"]["total"] == 1
    print(fd.run_splc())
    s = json.loads((d / "splc.json").read_text())["companies"]["ACME"]
    assert s["customers"] and s["customers"][0]["name"] == "MWI Veterinary Supply, Inc."
    assert any(c["ticker"] == "WMT" for c in s["customers"]), s["customers"]
    assert s["suppliers"][0]["anonymized"] is True
    assert s["reverse"] == [{"supplier": "Supplier Co", "ticker": "SUPC", "cik": "0000000055", "pct": 15.0, "basis": "receivables", "end": "2025-12-31",
                             "label": "Acme Corp", "filed": "2026-03-01", "url": "https://www.sec.gov/Archives/edgar/data/55/000000000926000009/"}], s["reverse"]
    assert "fresh" in fd.run_splc()  # weekly cadence respected


if __name__ == "__main__":
    test_e2e()
    print("ok e2e")
