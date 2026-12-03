"""Offline tests for OWN / SPLC parsing, plus a mocked end-to-end 13F run."""
import io
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ownership as own  # noqa: E402
import supplychain as sc  # noqa: E402


def test_norm_name():
    assert own.norm_name("Berkshire Hathaway Inc /DE/") == "BERKSHIREHATHAWAY"
    assert own.norm_name("BERKSHIRE HATHAWAY INC DEL") == "BERKSHIREHATHAWAY"
    assert own.norm_name("JPMORGAN CHASE & CO") == own.norm_name("JPMorgan Chase & Co.") == "JPMORGANCHASE"
    assert own.norm_name("AMAZON COM INC") == own.norm_name("Amazon.com, Inc.") or own.norm_name("AMAZON COM INC") == "AMAZON"
    assert own.norm_name("NVIDIA CORPORATION") == own.norm_name("NVIDIA CORP") == "NVIDIA"


def test_zip_links():
    html = ('<a href="/files/structureddata/data/form-13f-data-sets/01jun2026-31aug2026_form13f.zip">x</a>'
            '<a href="/files/structureddata/data/form-13f-data-sets/01mar2026-31may2026_form13f.zip">y</a>'
            '<a href="/files/x/2023q4_form13f.zip">z</a>')
    u = own.latest_13f_zip_urls(html, 2)
    assert u[0].endswith("01jun2026-31aug2026_form13f.zip") and u[1].endswith("01mar2026-31may2026_form13f.zip")
    assert u[0].startswith("https://www.sec.gov/")


def _tsv(rows, cols):
    return "\t".join(cols) + "\n" + "\n".join("\t".join(str(r.get(c, "")) for c in cols) for r in rows) + "\n"


SUBC = ["ACCESSION_NUMBER", "FILING_DATE", "SUBMISSIONTYPE", "CIK", "PERIODOFREPORT"]
COVC = ["ACCESSION_NUMBER", "REPORTCALENDARORQUARTER", "ISAMENDMENT", "AMENDMENTNO", "AMENDMENTTYPE", "FILINGMANAGER_NAME"]
INFC = ["ACCESSION_NUMBER", "INFOTABLE_SK", "NAMEOFISSUER", "TITLEOFCLASS", "CUSIP", "FIGI", "VALUE", "SSHPRNAMT", "SSHPRNAMTTYPE", "PUTCALL"]


def make_zip(subs, covers, infos):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("SUBMISSION.tsv", _tsv(subs, SUBC))
        z.writestr("COVERPAGE.tsv", _tsv(covers, COVC))
        z.writestr("INFOTABLE.tsv", _tsv(infos, INFC))
    return b.getvalue()


def test_pick_and_aggregate():
    subs = [{"ACCESSION_NUMBER": "a1", "FILING_DATE": "10-AUG-2026", "SUBMISSIONTYPE": "13F-HR", "CIK": "100", "PERIODOFREPORT": "30-JUN-2026"},
            {"ACCESSION_NUMBER": "a2", "FILING_DATE": "20-AUG-2026", "SUBMISSIONTYPE": "13F-HR/A", "CIK": "100", "PERIODOFREPORT": "30-JUN-2026"},
            {"ACCESSION_NUMBER": "b1", "FILING_DATE": "12-AUG-2026", "SUBMISSIONTYPE": "13F-HR", "CIK": "200", "PERIODOFREPORT": "30-JUN-2026"},
            {"ACCESSION_NUMBER": "b2", "FILING_DATE": "25-AUG-2026", "SUBMISSIONTYPE": "13F-HR/A", "CIK": "200", "PERIODOFREPORT": "30-JUN-2026"},
            {"ACCESSION_NUMBER": "c1", "FILING_DATE": "12-AUG-2026", "SUBMISSIONTYPE": "13F-HR", "CIK": "300", "PERIODOFREPORT": "31-MAR-2026"}]
    covers = [{"ACCESSION_NUMBER": "a1", "ISAMENDMENT": "N", "FILINGMANAGER_NAME": "Alpha Mgmt"},
              {"ACCESSION_NUMBER": "a2", "ISAMENDMENT": "Y", "AMENDMENTTYPE": "RESTATEMENT", "FILINGMANAGER_NAME": "Alpha Mgmt"},
              {"ACCESSION_NUMBER": "b1", "ISAMENDMENT": "N", "FILINGMANAGER_NAME": "Beta LP"},
              {"ACCESSION_NUMBER": "b2", "ISAMENDMENT": "Y", "AMENDMENTTYPE": "NEW HOLDINGS", "FILINGMANAGER_NAME": "Beta LP"},
              {"ACCESSION_NUMBER": "c1", "ISAMENDMENT": "N", "FILINGMANAGER_NAME": "Late Filer"}]
    period, acc_to_cik, names = own.pick_filings(subs, covers)
    assert period == "2026-06-30" and acc_to_cik == {"a2": "100", "b1": "200", "b2": "200"} and names["200"] == "Beta LP"
    infos = [{"ACCESSION_NUMBER": "a1", "NAMEOFISSUER": "APPLE INC", "CUSIP": "037833100", "VALUE": 999, "SSHPRNAMT": 999, "SSHPRNAMTTYPE": "SH"},
             {"ACCESSION_NUMBER": "a2", "NAMEOFISSUER": "APPLE INC", "CUSIP": "037833100", "VALUE": 2000, "SSHPRNAMT": 10, "SSHPRNAMTTYPE": "SH"},
             {"ACCESSION_NUMBER": "b1", "NAMEOFISSUER": "APPLE INC", "CUSIP": "037833100", "VALUE": 1000, "SSHPRNAMT": 5, "SSHPRNAMTTYPE": "SH"},
             {"ACCESSION_NUMBER": "b2", "NAMEOFISSUER": "APPLE INC", "CUSIP": "037833100", "VALUE": 400, "SSHPRNAMT": 2, "SSHPRNAMTTYPE": "SH"},
             {"ACCESSION_NUMBER": "b1", "NAMEOFISSUER": "APPLE INC", "CUSIP": "037833100", "VALUE": 50, "SSHPRNAMT": 1, "SSHPRNAMTTYPE": "SH", "PUTCALL": "Call"},
             {"ACCESSION_NUMBER": "b1", "NAMEOFISSUER": "ALPHABET INC", "CUSIP": "02079K305", "VALUE": 70, "SSHPRNAMT": 7, "SSHPRNAMTTYPE": "SH"},
             {"ACCESSION_NUMBER": "b1", "NAMEOFISSUER": "ALPHABET INC", "CUSIP": "02079K107", "VALUE": 90, "SSHPRNAMT": 9, "SSHPRNAMTTYPE": "SH"}]
    agg = own.aggregate_holdings(infos, acc_to_cik, {"APPLE", "ALPHABET"})
    assert agg["APPLE"]["037833100"] == {"100": [10, 2000], "200": [7, 1400]}
    assert own.choose_cusip("GOOGL", agg["ALPHABET"], {"02079K305": "GOOGL", "02079K107": "GOOG"}) == "02079K305"
    assert own.choose_cusip("GOOGL", agg["ALPHABET"], {}) == "02079K107"  # fallback: largest value
    tbl = own.holder_table(agg["APPLE"]["037833100"], {"100": [4, 0], "999": [3, 0]}, {"100": "Alpha", "200": "Beta", "999": "Gone"}, 100)
    assert tbl["holders"] == 2 and tbl["total_shares"] == 17 and tbl["inst_pct_out"] == 17.0
    assert tbl["new_positions"] == 1 and tbl["exited"] == 1
    assert tbl["top"][0][:2] == ["Alpha", "100"] and tbl["buyers"][0][0] == "Beta"
    assert tbl["sellers"][0][0] == "Gone" and tbl["sellers"][0][6] == "exited"


FORM4 = b"""<?xml version="1.0"?><ownershipDocument><issuer><issuerCik>0000320193</issuerCik></issuer>
<reportingOwner><reportingOwnerId><rptOwnerName>Doe Jane</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isDirector>0</isDirector><isOfficer>1</isOfficer><officerTitle>CFO</officerTitle></reportingOwnerRelationship></reportingOwner>
<nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>2026-11-02</value></transactionDate>
<transactionCoding><transactionCode>S</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>1000</value></transactionShares><transactionPricePerShare><value>250.5</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode></transactionAmounts>
<postTransactionAmounts><sharesOwnedFollowingTransaction><value>50000</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
<ownershipNature><directOrIndirectOwnership><value>D</value></directOrIndirectOwnership></ownershipNature></nonDerivativeTransaction>
<nonDerivativeTransaction><transactionDate><value>2026-11-03</value></transactionDate><transactionCoding><transactionCode>P</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>10</value></transactionShares><transactionPricePerShare><value>100</value></transactionPricePerShare><transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts>
<postTransactionAmounts><sharesOwnedFollowingTransaction><value>50010</value></sharesOwnedFollowingTransaction></postTransactionAmounts></nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>"""


def test_form4():
    import datetime as dt
    tx = own.parse_form4(FORM4)
    assert tx[0]["owner"] == "Doe Jane" and tx[0]["role"] == "CFO" and tx[0]["code"] == "S" and tx[0]["shares"] == 1000 and tx[0]["after"] == 50000
    s = own.insider_summary(tx, 90, dt.date(2026, 11, 21))
    assert s["sell_value"] == 250500 and s["buy_value"] == 1000 and s["buyers"] == 1
    assert own.raw_form4_url("0000320193", "0001140361-26-000001", "xslF345X05/form4.xml") == \
        "https://www.sec.gov/Archives/edgar/data/320193/000114036126000001/form4.xml"


def test_13g_header_and_ex21():
    hdr = """<SEC-HEADER>\nACCESSION NUMBER: x\nSUBJECT COMPANY:\n\n\tCOMPANY DATA:\n\t\tCOMPANY CONFORMED NAME:\t\t\tApple Inc.\n
FILED BY:\n\n\tCOMPANY DATA:\n\t\tCOMPANY CONFORMED NAME:\t\t\tVANGUARD GROUP INC\n\t\tCENTRAL INDEX KEY:\t\t\t0000102909\n"""
    assert own.filed_by_name(hdr) == "VANGUARD GROUP INC"
    html = """<table><tr><td>Name of Subsidiary</td><td>Jurisdiction of Incorporation</td></tr>
      <tr><td>Apple Operations International Limited</td><td>Ireland</td></tr>
      <tr><td><p>Braeburn&nbsp;Capital, Inc.</p></td><td></td><td>Nevada</td></tr><tr><td>x</td></tr></table>"""
    assert own.parse_ex21(html) == [["Apple Operations International Limited", "Ireland"], ["Braeburn Capital, Inc.", "Nevada"]]


def test_gleif():
    recs = [{"id": "L1", "attributes": {"entity": {"legalName": {"name": "Apple Hospitality REIT"}}, "registration": {"status": "ISSUED"}}},
            {"id": "L2", "attributes": {"entity": {"legalName": {"name": "Apple Inc."}}, "registration": {"status": "ISSUED"}}}]
    assert own.gleif_pick(recs, "Apple Inc.")["id"] == "L2"
    kids = [{"id": "K1", "attributes": {"entity": {"legalName": {"name": "Apple Distribution International Ltd"}, "legalAddress": {"country": "IE"}}}},
            {"id": "K2", "attributes": {"entity": {"legalName": {"name": "Apple Japan GK"}, "legalAddress": {"country": "JP"}}}},
            {"id": "K3", "attributes": {"entity": {"legalName": {"name": "Apple Operations Europe"}, "legalAddress": {"country": "IE"}}}}]
    s = own.gleif_children_summary(kids, 3)
    assert s["by_country"][0] == ("IE", 2) and s["total"] == 3


LAB = b"""<?xml version="1.0"?><link:linkbase xmlns:link="http://www.xbrl.org/2003/linkbase" xmlns:xlink="http://www.w3.org/1999/xlink">
<link:labelLink><link:loc xlink:type="locator" xlink:href="abc-20251231.xsd#abc_MWIVeterinarySupplyIncMember" xlink:label="loc_mwi"/>
<link:labelArc xlink:type="arc" xlink:from="loc_mwi" xlink:to="lab_mwi"/>
<link:label xlink:type="resource" xlink:label="lab_mwi" xlink:role="http://www.xbrl.org/2003/role/label">MWI Veterinary Supply, Inc. [Member]</link:label>
<link:label xlink:type="resource" xlink:label="lab_mwi" xlink:role="http://www.xbrl.org/2003/role/documentation">Long text</link:label>
</link:labelLink></link:linkbase>"""

INST = b"""<?xml version="1.0"?><xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
 xmlns:us-gaap="http://fasb.org/us-gaap/2025" xmlns:srt="http://fasb.org/srt/2025" xmlns:abc="http://abc.com/2025">
<xbrli:context id="c1"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">1</xbrli:identifier><xbrli:segment>
<xbrldi:explicitMember dimension="us-gaap:ConcentrationRiskByBenchmarkAxis">us-gaap:RevenueFromContractWithCustomerProductAndServiceBenchmarkMember</xbrldi:explicitMember>
<xbrldi:explicitMember dimension="us-gaap:ConcentrationRiskByTypeAxis">us-gaap:CustomerConcentrationRiskMember</xbrldi:explicitMember>
<xbrldi:explicitMember dimension="srt:MajorCustomersAxis">abc:MWIVeterinarySupplyIncMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
<xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="c0"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">1</xbrli:identifier><xbrli:segment>
<xbrldi:explicitMember dimension="us-gaap:ConcentrationRiskByBenchmarkAxis">us-gaap:RevenueFromContractWithCustomerProductAndServiceBenchmarkMember</xbrldi:explicitMember>
<xbrldi:explicitMember dimension="us-gaap:ConcentrationRiskByTypeAxis">us-gaap:CustomerConcentrationRiskMember</xbrldi:explicitMember>
<xbrldi:explicitMember dimension="srt:MajorCustomersAxis">abc:MWIVeterinarySupplyIncMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
<xbrli:period><xbrli:startDate>2024-01-01</xbrli:startDate><xbrli:endDate>2024-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="c2"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">1</xbrli:identifier><xbrli:segment>
<xbrldi:explicitMember dimension="us-gaap:ConcentrationRiskByBenchmarkAxis">us-gaap:CostOfGoodsAndServicesSoldMember</xbrldi:explicitMember>
<xbrldi:explicitMember dimension="us-gaap:ConcentrationRiskByTypeAxis">us-gaap:SupplierConcentrationRiskMember</xbrldi:explicitMember>
<xbrldi:explicitMember dimension="abc:MajorSuppliersAxis">abc:SupplierAMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
<xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="c3"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">1</xbrli:identifier><xbrli:segment>
<xbrldi:explicitMember dimension="us-gaap:ConcentrationRiskByBenchmarkAxis">us-gaap:AccountsReceivableMember</xbrldi:explicitMember>
<xbrldi:explicitMember dimension="srt:MajorCustomersAxis">abc:WalmartIncMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
<xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context>
<xbrli:context id="c4"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">1</xbrli:identifier></xbrli:entity>
<xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context>
<us-gaap:ConcentrationRiskPercentage1 contextRef="c1" unitRef="pure" decimals="2">0.22</us-gaap:ConcentrationRiskPercentage1>
<us-gaap:ConcentrationRiskPercentage1 contextRef="c0" unitRef="pure" decimals="2">0.21</us-gaap:ConcentrationRiskPercentage1>
<us-gaap:ConcentrationRiskPercentage1 contextRef="c2" unitRef="pure" decimals="2">0.61</us-gaap:ConcentrationRiskPercentage1>
<us-gaap:ConcentrationRiskPercentage1 contextRef="c3" unitRef="pure" decimals="2">15</us-gaap:ConcentrationRiskPercentage1>
<us-gaap:ConcentrationRiskPercentage1 contextRef="c4" unitRef="pure" decimals="2">0.5</us-gaap:ConcentrationRiskPercentage1>
</xbrli:xbrl>"""


def test_supply_chain_parse():
    labels = sc.parse_labels(LAB)
    assert labels == {"abc_MWIVeterinarySupplyIncMember": "MWI Veterinary Supply, Inc."}
    links = sc.parse_concentration(INST, labels)
    cust = [l for l in links if l["rel"] == "customer"]
    sup = [l for l in links if l["rel"] == "supplier"]
    mwi = next(l for l in cust if l["basis"] == "revenue")
    assert mwi["name"] == "MWI Veterinary Supply, Inc." and mwi["pct"] == 22.0 and mwi["end"] == "2025-12-31" and not mwi["anonymized"]
    wal = next(l for l in cust if l["basis"] == "receivables")
    assert wal["name"] == "Walmart Inc" and wal["pct"] == 15.0
    assert sup == [{"name": "Supplier A", "rel": "supplier", "basis": "purchases", "pct": 61.0, "start": "2025-01-01", "end": "2025-12-31", "anonymized": True}]
    assert len(links) == 3  # the undimensioned fact is ignored


def test_splc_helpers():
    assert sc.instance_and_label_files({"directory": {"item": [{"name": "abc-20251231.htm"}, {"name": "abc-20251231_htm.xml"}, {"name": "abc-20251231_lab.xml"}, {"name": "abc-20251231.xsd"}]}}) == ("abc-20251231_htm.xml", "abc-20251231_lab.xml")
    assert sc.instance_and_label_files({"directory": {"item": [{"name": "abc-20101231.xml"}, {"name": "abc-20101231_cal.xml"}]}})[0] == "abc-20101231.xml"
    v = sc.name_variants("NVIDIA CORP")
    assert v == ["NVIDIA Corporation", "NVIDIA Corp", "NVIDIA"]
    assert sc.name_variants("JPMORGAN CHASE & CO") == ["JPMORGAN CHASE & Co", "JPMORGAN CHASE"]
    assert sc.name_variants("Apple Inc.") == ["Apple Inc", "Apple"]
    t = {own.norm_name("Apple Inc."): "AAPL", own.norm_name("Walmart Inc."): "WMT"}
    assert sc.match_counterparty("Apple Inc. [Member]", t) == "AAPL" and sc.match_counterparty("Apple", t) == "AAPL"
    assert sc.match_counterparty("Customer A", t) is None
    assert sc.ANON.match("Customer A") and sc.ANON.match("Customer 2") and not sc.ANON.match("Customer Alpha Holdings")


def test_own13f_end_to_end(tmp_path=None):
    """Mock sec.gov + OpenFIGI and run the 13F step through fetch_data."""
    import tempfile
    import fetch_data as fd
    d = Path(tempfile.mkdtemp())
    fd.DATA = d
    cols_s, cols_c = SUBC, COVC
    z_new = make_zip([{"ACCESSION_NUMBER": "n1", "FILING_DATE": "10-NOV-2026", "SUBMISSIONTYPE": "13F-HR", "CIK": "1", "PERIODOFREPORT": "30-SEP-2026"}],
                     [{"ACCESSION_NUMBER": "n1", "ISAMENDMENT": "N", "FILINGMANAGER_NAME": "Vanguard Group Inc"}],
                     [{"ACCESSION_NUMBER": "n1", "NAMEOFISSUER": "APPLE INC", "CUSIP": "037833100", "VALUE": 5000, "SSHPRNAMT": 20, "SSHPRNAMTTYPE": "SH"}])
    z_old = make_zip([{"ACCESSION_NUMBER": "o1", "FILING_DATE": "10-AUG-2026", "SUBMISSIONTYPE": "13F-HR", "CIK": "1", "PERIODOFREPORT": "30-JUN-2026"}],
                     [{"ACCESSION_NUMBER": "o1", "ISAMENDMENT": "N", "FILINGMANAGER_NAME": "Vanguard Group Inc"}],
                     [{"ACCESSION_NUMBER": "o1", "NAMEOFISSUER": "APPLE INC", "CUSIP": "037833100", "VALUE": 4000, "SSHPRNAMT": 15, "SSHPRNAMTTYPE": "SH"}])
    page = '<a href="/f/01sep2026-30nov2026_form13f.zip">a</a><a href="/f/01jun2026-31aug2026_form13f.zip">b</a>'
    def fake_get(url, **kw):
        if url.endswith("form-13f"):
            return page.encode()
        return z_new if "01sep2026" in url else z_old
    fd.http_get = fake_get
    fd.openfigi_tickers = lambda cusips: {"037833100": "AAPL"}
    res = fd.own_13f([{"ticker": "AAPL", "name": "Apple Inc.", "shares_out": 100}], "ua x@y")
    a = res["AAPL"]
    assert a["period"] == "2026-09-30" and a["prev_period"] == "2026-06-30" and a["holders"] == 1
    assert a["top"][0] == ["Vanguard Group Inc", "1", 20, 5000, 20.0, 5, ""]
    # second call is served from cache (no download)
    fd.http_get = lambda url, **kw: page.encode() if url.endswith("form-13f") else (_ for _ in ()).throw(AssertionError("re-downloaded"))
    assert fd.own_13f([{"ticker": "AAPL", "name": "Apple Inc.", "shares_out": 100}], "ua x@y")["AAPL"]["holders"] == 1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
