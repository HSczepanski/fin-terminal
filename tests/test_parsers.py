"""Offline tests for the pipeline's parsers. Run: python -m pytest tests -q  (or python tests/test_parsers.py)"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import fetch_data as f  # noqa: E402

FRED_NEW = "observation_date,DGS10\n2026-11-17,4.10\n2026-11-18,.\n2026-11-19,4.12\n2026-11-20,\n"
FRED_OLD = "DATE,UNRATE\n2025-10-01,4.1\n2025-11-01,4.2\n"

TREASURY = ('﻿Date,"1 Mo","1.5 Month","2 Mo","3 Mo","4 Mo","6 Mo","1 Yr","2 Yr","3 Yr","5 Yr","7 Yr","10 Yr","20 Yr","30 Yr"\n'
            '11/20/2026,3.95,3.94,3.93,3.90,3.88,3.80,3.65,3.50,3.48,3.55,3.70,3.95,4.45,4.55\n'
            '11/13/2026,3.97,3.96,3.94,3.92,3.90,3.83,3.70,3.55,3.52,3.58,3.73,3.98,4.47,4.58\n'
            '10/20/2026,4.00,,3.98,3.95,3.93,3.86,3.72,3.60,3.57,3.62,3.76,4.00,4.50,4.60\n')


def test_fred_csv():
    a = f.parse_fred_csv(FRED_NEW)
    assert a == [("2026-11-17", 4.10), ("2026-11-19", 4.12)]
    b = f.parse_fred_csv(FRED_OLD)
    assert b[-1] == ("2025-11-01", 4.2)


def test_transforms():
    monthly = [(f"{y}-{m:02d}-01", 100 + (y - 2024) * 12 + m) for y in (2024, 2025) for m in range(1, 13)]
    yoy = f.transform_series(monthly, "yoy")
    assert yoy[0][0] == "2025-01-01"
    assert abs(yoy[0][1] - (113 / 101 - 1) * 100) < 1e-3
    diff = f.transform_series([("a", 1.0), ("b", 3.5), ("c", 3.0)], "diff")
    assert diff == [("b", 2.5), ("c", -0.5)]


def test_summarize():
    obs = [((dt.date(2026, 1, 1) + dt.timedelta(days=i)).isoformat(), float(i)) for i in range(400)]
    s = f.summarize(obs)
    assert s["last"] == 399.0 and s["prev"] == 398.0
    assert s["chg_1m"] == 30.0 and s["chg_1y"] == 365.0


def test_treasury_curve():
    rows = f.parse_treasury_csv(TREASURY)
    assert rows["2026-11-20"]["10 Yr"] == 3.95
    assert "1.5 Month" not in rows["2026-10-20"]  # blank dropped
    c = f.build_curve(rows, "test")
    assert c["as_of"] == "2026-11-20"
    labels = [s["label"] for s in c["snapshots"]]
    assert labels[:3] == ["Latest", "1W ago", "1M ago"]
    assert c["snapshots"][1]["date"] == "2026-11-13"
    assert c["snapshots"][2]["date"] == "2026-10-20"
    assert c["spread_history"][-1] == ["2026-11-20", 0.45, 0.05]


def test_auction_clean():
    r = f.clean_auction({"auction_date": "2026-11-18", "security_term": "20-Year", "cusip": "912810UA4",
                         "high_yield": "4.512", "bid_to_cover_ratio": "2.61", "offering_amt": "16000000000",
                         "high_discnt_rate": "null", "reopening": "Yes"})
    assert r["high_yield"] == 4.512 and r["bid_to_cover_ratio"] == 2.61
    assert r["offering_amt"] == 16e9 and "high_discnt_rate" not in r
    assert r["cusip"] == "912810UA4" and r["auction_date"] == "2026-11-18"


def test_pick_facts():
    facts = {"facts": {"us-gaap": {
        "Revenues": {"units": {"USD": [
            {"start": "2024-10-01", "end": "2025-09-30", "val": 100, "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2025-11-01"},
            {"start": "2024-10-01", "end": "2025-09-30", "val": 101, "fy": 2026, "fp": "FY", "form": "10-K", "filed": "2026-11-01"},
            {"start": "2025-10-01", "end": "2025-12-31", "val": 30, "fy": 2026, "fp": "Q1", "form": "10-Q", "filed": "2026-02-01"},
            {"start": "2025-10-01", "end": "2026-03-31", "val": 55, "fy": 2026, "fp": "Q2", "form": "10-Q", "filed": "2026-05-01"},
            {"start": "2025-10-01", "end": "2025-12-31", "val": 30, "fy": 2026, "fp": "Q1", "form": "8-K", "filed": "2026-01-20"},
        ]}},
        "Assets": {"units": {"USD": [
            {"end": "2025-09-30", "val": 900, "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2025-11-01"},
            {"end": "2025-12-31", "val": 950, "fy": 2026, "fp": "Q1", "form": "10-Q", "filed": "2026-02-01"},
        ]}},
    }}}
    a, q = f.pick_facts(facts, ["SalesRevenueNet", "Revenues"], balance=False)
    assert [r["val"] for r in a] == [101]          # restated value wins
    assert [r["val"] for r in q] == [30]           # 6-month YTD and 8-K excluded
    a, q = f.pick_facts(facts, ["Assets"], balance=True)
    assert a[0]["val"] == 900 and q[0]["val"] == 950


def test_tga():
    rows = [
        {"record_date": "2026-11-19", "account_type": "Treasury General Account (TGA) Opening Balance", "open_today_bal": "850000", "close_today_bal": "null"},
        {"record_date": "2026-11-19", "account_type": "Treasury General Account (TGA) Closing Balance", "open_today_bal": "861234", "close_today_bal": "null"},
        {"record_date": "2026-11-20", "account_type": "Treasury General Account (TGA) Closing Balance", "open_today_bal": "870000", "close_today_bal": None},
        {"record_date": "2021-01-04", "account_type": "Federal Reserve Account", "open_today_bal": "1", "close_today_bal": "2"},
    ]
    assert f.parse_tga(rows) == [["2026-11-19", 861.2], ["2026-11-20", 870.0]]


def test_cot():
    tff = [{"report_date_as_yyyy_mm_dd": "2026-11-10T00:00:00.000", "market_and_exchange_names": "E-MINI S&P 500 - CME",
            "lev_money_positions_long": "100", "lev_money_positions_short": "300", "asset_mgr_positions_long": "900",
            "asset_mgr_positions_short": "100", "dealer_positions_long_all": "50", "dealer_positions_short_all": "40", "open_interest_all": "2000"},
           {"report_date_as_yyyy_mm_dd": "2026-11-17T00:00:00.000", "market_and_exchange_names": "E-MINI S&P 500 - CME",
            "lev_money_positions_long": "150", "lev_money_positions_short": "250", "asset_mgr_positions_long": "950",
            "asset_mgr_positions_short": "100", "dealer_positions_long_all": "60", "dealer_positions_short_all": "40", "open_interest_all": "2100"}]
    m = f.build_cot_market("13874A", "ES", "tff", "Equity", list(reversed(tff)))
    assert m["date"] == "2026-11-17" and m["spec_net"] == -100 and m["spec_chg"] == 100
    assert m["inst_net"] == 850 and m["spec_percentile"] == 100 and m["oi"] == 2100
    dis = {"m_money_positions_long_all": "500", "m_money_positions_short_all": "200", "prod_merc_positions_long": "10",
           "prod_merc_positions_short": "400", "swap_positions_long_all": "5", "swap__positions_short_all": "7", "open_interest_all": "1000"}
    n = f.cot_net(dis, "disagg")
    assert n == {"spec": 300, "inst": -390, "dealer": -2, "oi": 1000}


def test_ecb():
    text = "KEY,FREQ,TIME_PERIOD,OBS_VALUE,OBS_STATUS\nEST.B.X.WT,B,2026-11-19,1.93,A\nEST.B.X.WT,B,2026-11-20,1.92,A\n"
    assert f.parse_ecb_csv(text) == [("2026-11-19", 1.93), ("2026-11-20", 1.92)]
    assert f.parse_ecb_csv("TIME_PERIOD,OBS_VALUE\n2026-10,2.1\n2026-09,NaN\n") == [("2026-10-01", 2.1)]


def test_rss():
    xml = b"""<?xml version="1.0"?><rss><channel><item><title>Federal Reserve issues FOMC statement</title>
      <link>https://www.federalreserve.gov/newsevents/pressreleases/monetary20261028a.htm</link>
      <pubDate>Wed, 28 Oct 2026 18:00:00 GMT</pubDate><category>Monetary Policy</category></item></channel></rss>"""
    it = f.parse_rss(xml, "Press")[0]
    assert it["title"].startswith("Federal Reserve issues") and it["date"].startswith("2026-10-28T18:00")
    assert it["category"] == "Monetary Policy"


def test_investing_csv():
    text = '\ufeff"Date","Price","Open","High","Low","Vol.","Change %"\n"11/20/2026","5,912.40","5,900.00","5,930.10","5,880.20","","0.42%"\n"11/19/2026","5,887.60","5,870.00","5,899.00","5,860.00","","-0.10%"\n'
    assert f.parse_investing_csv(text) == [("2026-11-19", 5887.6), ("2026-11-20", 5912.4)]
    assert f.parse_investing_csv('Date,Price\n"Nov 20, 2026",4.12\n') == [("2026-11-20", 4.12)]


def test_portwatch():
    meta = [{"portid": "chokepoint6", "portname": "Strait of Hormuz", "lat": 26.6, "lon": 56.3, "industry_top1": "Mineral Fuels", "vessel_count_tanker": 12000.0}]
    daily = []
    for back in range(0, 380):
        d = (dt.date(2026, 11, 15) - dt.timedelta(days=back)).isoformat()
        daily.append({"date": d, "portid": "chokepoint6", "portname": "Strait of Hormuz", "n_tanker": 40 if back < 7 else 50,
                      "n_container": 10, "n_dry_bulk": 5, "n_general_cargo": 2, "n_roro": 1, "n_total": 58, "capacity_tanker": 4000000, "capacity": 5000000})
    daily.append({"date": 1763164800000, "portid": "chokepoint99", "portname": "Nowhere"})  # no metadata -> dropped
    cps = f.build_portwatch(meta, daily, 400)
    assert len(cps) == 1 and cps[0]["name"] == "Strait of Hormuz" and cps[0]["as_of"] == "2026-11-15"
    assert cps[0]["tanker_7d"] == 40 and cps[0]["tanker_yoy"] == -20.0
    assert f.pw_date(1763164800000) == "2025-11-15"


def test_ais():
    pos, types = {}, {}
    f.ais_ingest({"MessageType": "ShipStaticData", "MetaData": {"MMSI": 538001, "ShipName": "FRONT ALPHA "},
                  "Message": {"ShipStaticData": {"UserID": 538001, "Type": 80, "Name": "FRONT ALPHA", "Destination": "NINGBO",
                                                 "MaximumStaticDraught": 20.5, "Dimension": {"A": 250, "B": 83, "C": 30, "D": 30}}}}, pos, types, "2026-11-21T00:00:00Z")
    f.ais_ingest({"MessageType": "PositionReport", "MetaData": {"MMSI": 538001, "time_utc": "t1"},
                  "Message": {"PositionReport": {"Latitude": 26.5, "Longitude": 56.4, "Sog": 12.1, "Cog": 90}}}, pos, types, "now")
    f.ais_ingest({"MessageType": "PositionReport", "MetaData": {"MMSI": 111}, "Message": {"PositionReport": {"Latitude": 91, "Longitude": 181}}}, pos, types, "now")
    f.ais_ingest({"MessageType": "PositionReport", "MetaData": {"MMSI": 222}, "Message": {"PositionReport": {"Latitude": 1.2, "Longitude": 103.8, "Sog": 0}}}, pos, types, "now")
    types["222"] = {"type": 71}
    snap = f.ais_snapshot(pos, types)
    assert snap["tankers"] == [[56.4, 26.5, 12.1, 90, "538001", "FRONT ALPHA", "NINGBO", 20.5, 333, "t1"]]
    assert snap["cargo"] == [[103.8, 1.2, 0, None]] and snap["positions_seen"] == 2
    assert f.ais_category(84) == "tanker" and f.ais_category("70") == "cargo" and f.ais_category(30) is None


def test_pick_facts_tag_switch():
    import fetch_data as fd
    usd = lambda y, v: {"start": f"{y}-01-01", "end": f"{y}-12-31", "val": v, "fy": y, "fp": "FY", "form": "10-K", "filed": f"{y + 1}-02-01"}  # noqa: E731
    facts = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [usd(2023, 176), usd(2024, 185)]}},
                                   "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [usd(2024, 180), usd(2025, 190)]}}}}}
    a, _ = fd.pick_facts(facts, ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"], False)
    assert [(r["end"][:4], r["val"]) for r in a] == [("2023", 176), ("2024", 185), ("2025", 190)]
    assert a[-1]["tag"] == "RevenueFromContractWithCustomerExcludingAssessedTax"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
