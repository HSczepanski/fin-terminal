"""What the data pipeline pulls. Edit this file to change the terminal's coverage."""

# Equities pulled from SEC EDGAR (filings + XBRL fundamentals).
# Use the ticker as listed in https://www.sec.gov/files/company_tickers.json (class shares use "-", e.g. BRK-B).
WATCHLIST = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "JPM", "XOM", "BRK-B", "UNH"]

# FRED series pulled via the public fredgraph CSV endpoint (no API key needed).
# transform: None = level, "yoy" = % change vs 12 months earlier, "diff" = change vs prior observation.
FRED_SERIES = [
    # id, display name, group, units, transform
    ("DFF", "Fed Funds Effective", "Rates", "%", None),
    ("SOFR", "SOFR", "Rates", "%", None),
    ("DGS3MO", "UST 3M", "Rates", "%", None),
    ("DGS2", "UST 2Y", "Rates", "%", None),
    ("DGS5", "UST 5Y", "Rates", "%", None),
    ("DGS10", "UST 10Y", "Rates", "%", None),
    ("DGS30", "UST 30Y", "Rates", "%", None),
    ("T10Y2Y", "10Y-2Y Spread", "Rates", "pp", None),
    ("T10Y3M", "10Y-3M Spread", "Rates", "pp", None),
    ("DFII10", "10Y TIPS Real Yield", "Rates", "%", None),
    ("T10YIE", "10Y Breakeven Inflation", "Inflation", "%", None),
    ("MORTGAGE30US", "30Y Mortgage (Freddie)", "Rates", "%", None),
    ("BAMLC0A0CM", "IG Corp OAS", "Credit", "%", None),
    ("BAMLH0A0HYM2", "HY Corp OAS", "Credit", "%", None),
    ("NFCI", "Chicago Fed NFCI", "Credit", "idx", None),
    ("CPIAUCSL", "CPI YoY", "Inflation", "%", "yoy"),
    ("CPILFESL", "Core CPI YoY", "Inflation", "%", "yoy"),
    ("PCEPILFE", "Core PCE YoY", "Inflation", "%", "yoy"),
    ("UNRATE", "Unemployment Rate", "Labor", "%", None),
    ("PAYEMS", "Nonfarm Payrolls Chg", "Labor", "k", "diff"),
    ("ICSA", "Initial Jobless Claims", "Labor", "k", None),
    ("A191RL1Q225SBEA", "Real GDP (q/q SAAR)", "Growth", "%", None),
    ("INDPRO", "Industrial Production YoY", "Growth", "%", "yoy"),
    ("RSAFS", "Retail Sales YoY", "Growth", "%", "yoy"),
    ("VIXCLS", "VIX", "Markets", "idx", None),
    ("DTWEXBGS", "Broad USD Index", "Markets", "idx", None),
    ("DCOILWTICO", "WTI Crude (spot)", "Markets", "$/bbl", None),
    ("WALCL", "Fed Balance Sheet", "Fed", "$bn", None),
    ("RRPONTSYD", "ON RRP Usage", "Fed", "$bn", None),
    # CPI detail (YoY computed from SA indexes)
    ("CUSR0000SAH1", "CPI Shelter YoY", "Inflation", "%", "yoy"),
    ("CUSR0000SASLE", "CPI Services ex-Energy YoY", "Inflation", "%", "yoy"),
    ("CUSR0000SACL1E", "CPI Core Goods YoY", "Inflation", "%", "yoy"),
    ("CPIUFDSL", "CPI Food YoY", "Inflation", "%", "yoy"),
    ("CPIENGSL", "CPI Energy YoY", "Inflation", "%", "yoy"),
    ("PPIFIS", "PPI Final Demand YoY", "Inflation", "%", "yoy"),
    # Labor / activity / housing / sentiment
    ("JTSJOL", "JOLTS Job Openings", "Labor", "k", None),
    ("CES0500000003", "Avg Hourly Earnings YoY", "Labor", "%", "yoy"),
    ("HOUST", "Housing Starts (SAAR)", "Growth", "k", None),
    ("PERMIT", "Building Permits (SAAR)", "Growth", "k", None),
    ("UMCSENT", "UMich Consumer Sentiment", "Growth", "idx", None),
    ("TCU", "Capacity Utilization", "Growth", "%", None),
    # Markets used by CORR (daily)
    ("SP500", "S&P 500", "Markets", "idx", None),
    ("NASDAQCOM", "Nasdaq Composite", "Markets", "idx", None),
    ("DEXJPUS", "USDJPY (H.10 noon)", "Markets", "idx", None),
    ("DEXUSEU", "EURUSD (H.10 noon)", "Markets", "fx", None),
    ("GASREGW", "US Gasoline Retail", "Markets", "$/gal", None),
    ("WCESTUS1", "US Crude Stocks ex-SPR", "Markets", "mbbl", None),
    # Global 10Y government yields (OECD, monthly)
    ("IRLTLT01DEM156N", "Germany 10Y (monthly)", "Global", "%", None),
    ("IRLTLT01GBM156N", "UK 10Y (monthly)", "Global", "%", None),
    ("IRLTLT01JPM156N", "Japan 10Y (monthly)", "Global", "%", None),
    ("IRLTLT01ITM156N", "Italy 10Y (monthly)", "Global", "%", None),
    ("IRLTLT01CAM156N", "Canada 10Y (monthly)", "Global", "%", None),
]

# Unit rescaling applied after download (FRED native units -> display units).
FRED_SCALE = {
    "ICSA": 0.001,      # persons -> thousands
    "WALCL": 0.001,     # $ millions -> $ billions
    "WCESTUS1": 0.001,  # thousand barrels -> million barrels
    # PAYEMS is already in thousands; RRPONTSYD is already in $ billions.
}

# Treasury par yield curve tenors, in display order (Treasury CSV column names).
CURVE_TENORS = ["1 Mo", "2 Mo", "3 Mo", "4 Mo", "6 Mo", "1 Yr", "2 Yr", "3 Yr", "5 Yr", "7 Yr", "10 Yr", "20 Yr", "30 Yr"]
# FRED fallback if home.treasury.gov is unreachable.
CURVE_FRED_FALLBACK = {
    "1 Mo": "DGS1MO", "3 Mo": "DGS3MO", "6 Mo": "DGS6MO", "1 Yr": "DGS1", "2 Yr": "DGS2", "3 Yr": "DGS3",
    "5 Yr": "DGS5", "7 Yr": "DGS7", "10 Yr": "DGS10", "20 Yr": "DGS20", "30 Yr": "DGS30",
}

# FOMC meeting dates (federalreserve.gov/monetarypolicy/fomccalendars.htm, checked 2026-11-21).
# "sep": meeting with a Summary of Economic Projections. Dates are tentative until confirmed at the prior meeting.
FOMC_MEETINGS = [
    ("2026-01-27", "2026-01-28", False), ("2026-03-17", "2026-03-18", True),
    ("2026-04-28", "2026-04-29", False), ("2026-06-16", "2026-06-17", True),
    ("2026-07-28", "2026-07-29", False), ("2026-09-15", "2026-09-16", True),
    ("2026-10-27", "2026-10-28", False), ("2026-12-08", "2026-12-09", True),
    ("2027-01-26", "2027-01-27", False), ("2027-03-16", "2027-03-17", False),
    ("2027-04-27", "2027-04-28", False), ("2027-06-08", "2027-06-09", False),
    ("2027-07-27", "2027-07-28", False), ("2027-09-14", "2027-09-15", False),
    ("2027-10-26", "2027-10-27", False), ("2027-11-16", "2027-11-17", False),
]
# The Fed had not marked 2027 SEP meetings as of the date above; update when it does.

# XBRL concepts pulled from SEC companyfacts, with fallbacks in priority order.
XBRL_CONCEPTS = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
                "RevenuesNetOfInterestExpense"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "eps_diluted": ["EarningsPerShareDiluted"],
    "cfo": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "total_assets": ["Assets"],
    "lt_debt": ["LongTermDebtNoncurrent", "LongTermDebt"],
    "equity": ["StockholdersEquity",
               "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
}
BALANCE_ITEMS = {"cash", "total_assets", "lt_debt", "equity"}  # point-in-time (no start date)

# ---------------------------------------------------------------- CFTC Commitments of Traders
# (CFTC contract market code, label, report, group). report: "tff" = Traders in Financial Futures,
# "disagg" = Disaggregated (commodities). Futures-only reports, published Fridays for Tuesday positions.
# Codes are listed on each market's line in the CFTC report; a code that returns no rows is logged under SRC.
COT_MARKETS = [
    ("13874A", "E-mini S&P 500", "tff", "Equity"),
    ("209742", "E-mini Nasdaq-100", "tff", "Equity"),
    ("1170E1", "VIX futures", "tff", "Equity"),
    ("042601", "2Y T-Note", "tff", "Rates"),
    ("044601", "5Y T-Note", "tff", "Rates"),
    ("043602", "10Y T-Note", "tff", "Rates"),
    ("020601", "T-Bond", "tff", "Rates"),
    ("134741", "3M SOFR", "tff", "Rates"),
    ("099741", "Euro FX", "tff", "FX"),
    ("097741", "Japanese Yen", "tff", "FX"),
    ("096742", "British Pound", "tff", "FX"),
    ("098662", "USD Index (ICE)", "tff", "FX"),
    ("133741", "Bitcoin (CME)", "tff", "FX"),
    ("067651", "WTI Crude (NYMEX)", "disagg", "Energy"),
    ("023651", "Nat Gas Henry Hub", "disagg", "Energy"),
    ("088691", "Gold", "disagg", "Metals"),
    ("084691", "Silver", "disagg", "Metals"),
    ("085692", "Copper", "disagg", "Metals"),
    ("002602", "Corn", "disagg", "Ags"),
    ("005602", "Soybeans", "disagg", "Ags"),
]
COT_DATASETS = {"tff": "gpe5-46if", "disagg": "72hh-3qpy"}
COT_YEARS = 3

# ---------------------------------------------------------------- ECB Data Portal (no key)
# (id, dataflow, series key, name, group, units). IDs must be letters/digits only.
ECB_SERIES = [
    ("ESTR", "EST", "B.EU000A2X2A25.WT", "Euro Short-Term Rate (ESTR)", "Euro area", "%"),
    ("ECBDFR", "FM", "B.U2.EUR.4F.KR.DFR.LEV", "ECB Deposit Facility Rate", "Euro area", "%"),
    ("EAGB2Y", "YC", "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_2Y", "Euro AAA Govt 2Y", "Euro area", "%"),
    ("EAGB10Y", "YC", "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y", "Euro AAA Govt 10Y", "Euro area", "%"),
    ("EAHICP", "ICP", "M.U2.N.000000.4.ANR", "Euro Area HICP YoY", "Euro area", "%"),
    ("EURUSDREF", "EXR", "D.USD.EUR.SP00.A", "EURUSD (ECB reference)", "Euro area", "fx"),
]

# ---------------------------------------------------------------- Federal Reserve RSS feeds
FED_FEEDS = [
    ("Press", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("Speech", "https://www.federalreserve.gov/feeds/speeches.xml"),
    ("Testimony", "https://www.federalreserve.gov/feeds/testimony.xml"),
]

# ---------------------------------------------------------------- FRED release calendar
# Needs a free FRED API key (https://fred.stlouisfed.org/docs/api/api_key.html) in the FRED_API_KEY secret.
# Releases whose name contains one of these are flagged "major" in the calendar.
MAJOR_RELEASES = [
    "Employment Situation", "Consumer Price Index", "Producer Price Index", "Gross Domestic Product",
    "Personal Income and Outlays", "Retail", "Industrial Production", "Job Openings",
    "Unemployment Insurance Weekly Claims", "New Residential Construction", "Surveys of Consumers",
    "FOMC", "H.4.1", "Employment Cost Index", "International Trade", "Manufacturers' Shipments",
    "Construction Spending", "JOLTS",
]

# ---------------------------------------------------------------- Shipping (GLOBE view)
# IMF PortWatch: daily transit calls by vessel type for ~28 chokepoints (free, no key).
PORTWATCH_DAILY = "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Chokepoints_Data/FeatureServer/0/query"
PORTWATCH_META = "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/PortWatch_chokepoints_database/FeatureServer/0/query"
PORTWATCH_DAYS = 400   # enough for a year-over-year comparison of the latest 7-day window

# AISStream.io live AIS snapshot (free key at aisstream.io -> AISSTREAM_API_KEY secret). Terrestrial receivers:
# good coverage near coasts and in busy straits, sparse mid-ocean.
AIS_SECONDS = 150            # how long each run listens
AIS_MAX_TANKERS = 8000
AIS_MAX_CARGO = 8000
AIS_TYPE_CACHE_DAYS = 45     # ship types arrive in static messages (~every 6 min); cache them across runs

# ---------------------------------------------------------------- Ownership (OWN) and supply chain (SPLC)
# Both run for the WATCHLIST. Optional free OpenFIGI key (OPENFIGI_API_KEY) raises CUSIP-mapping limits.
OWN_TOP_HOLDERS = 25
OWN_INSIDER_DAYS = 180          # Form 4 look-back
OWN_MAX_FORM4 = 60              # per company per run (cached by accession, so later runs fetch only new ones)
OWN_MAX_13DG = 15
GLEIF_REFRESH_DAYS = 7
# If GLEIF name matching picks the wrong entity, pin the LEI here: {"AAPL": "HWUPKR0MPOU8FGXBT394"}
LEI_OVERRIDES = {"AAPL": "HWUPKR0MPOU8FGXBT394"}

SPLC_REFRESH_DAYS = 7           # supply-chain graph is rebuilt weekly (10-K data changes slowly)
SPLC_REVERSE_CANDIDATES = 20    # other filers checked per company for "we sell to X" disclosures
SPLC_LOOKBACK_DAYS = 500        # 10-Ks filed in roughly the last 16 months
