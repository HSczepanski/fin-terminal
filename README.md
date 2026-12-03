# FT Terminal

An open-source, Bloomberg-style market terminal built only on **free, primary-source data**. It works on a phone and a laptop, has no servers to run, and costs $0 to host.

```
> AAPL GP      price chart            > YC     Treasury curve & spreads
> MSFT FA      SEC XBRL financials    > FED    FOMC calendar, SOFR/EFFR, balance sheet
> JPM CF       SEC filings            > AUC    Treasury auctions (schedule + results)
> NVDA         company overview (DES) > ECST   US macro dashboard (FRED)
> S CPILFESL   any FRED series        > ECO    economic calendar
> FUT          CME/ICE contract specs > HEAT / EQS / WEI / FX / N   live TradingView panels
> COT          CFTC positioning       > GLBR   global rates (ECB, €STR, sovereign 10Ys)
> LIQ          Fed/TGA/RRP liquidity  > CORR   correlation matrix & pairs
> COMP         SEC-based comps        > IMP    import Investing.com CSV history
> GLOBE        3D globe: oil tankers (live AIS), chokepoint traffic (IMF PortWatch), supply-chain routes
> AAPL OWN     13F holders + QoQ changes, insider trades, 5%+ holders, corporate tree
> INS          insider (Form 4) & 5%+ holder (13D/13G) wire across the watchlist, refreshed every run
> NVDA SPLC    disclosed customers & suppliers network (SEC XBRL)
```

## How it works

```
GitHub Actions (cron, 3x weekdays)          GitHub Pages (static site)
  scripts/fetch_data.py  ──writes──▶  data/*.json  ◀──reads──  index.html + assets/app.js
     FRED · Treasury · NY Fed · SEC EDGAR                         + TradingView embed widgets (live)
```

- **Scheduled data** (FRED, Treasury, NY Fed, SEC) is pulled server-side by GitHub Actions and committed as JSON. That sidesteps browser CORS limits, respects SEC's fair-access rules, and leaves a version history of every refresh.
- **Live market data** (quotes, charts, heatmap, screener, calendar, news) comes from TradingView's free embed widgets, which load directly in the browser.
- Each feed is independent. If one source fails, the previous file is kept and the failure shows under `SRC`.

## Data sources

| Source | What it feeds | Access |
|---|---|---|
| TradingView | Live quotes, charts, heatmap, screener, economic calendar, news | Free embed widgets |
| FRED (St. Louis Fed) | Rates, inflation, labor, growth, credit spreads, Fed balance sheet | `fredgraph.csv`, no key |
| U.S. Treasury | Daily par yield curve; auction schedule & results (Fiscal Data API) | Public CSV / API |
| NY Fed Markets API | SOFR, EFFR, OBFR, TGCR, BGCR, target range | Public API |
| Federal Reserve | FOMC calendar (in `scripts/config.py`), H.15/H.4.1 links | Public |
| SEC EDGAR | Filings + XBRL financials + comps for the watchlist | Public API (User-Agent with email required) |
| Treasury Fiscal Data | Treasury cash balance (TGA), Debt to the Penny | Public API |
| CFTC | Commitments of Traders for 20 futures markets (TFF + Disaggregated) | Public Socrata API |
| ECB Data Portal | €STR, deposit facility rate, euro AAA 2Y/10Y, HICP, EURUSD reference | Public SDMX API |
| Fed RSS | Press releases, speeches, testimony | Public feeds |
| FRED API | Official US data-release calendar | Free key (optional) |
| IMF PortWatch | Daily transits by vessel type (tanker, container, dry bulk…) at ~28 maritime chokepoints | Public ArcGIS API |
| AISStream.io | Live AIS positions of tankers and cargo ships (snapshot each run) | Free key (optional) |
| VesselFinder | Live vessel map on GLOBE | Free embed |
| SEC 13F data sets | Institutional holders, quarter-over-quarter changes (OWN) | Quarterly zips |
| SEC Forms 4, 13D/13G, 10-K Ex-21 | Insider trades, 5%+ holders, subsidiaries (OWN) | Public filings |
| GLEIF Level 2 | Corporate parents and subsidiaries worldwide (OWN) | Public API |
| OpenFIGI | CUSIP → ticker check for share classes (OWN) | Free API (optional key) |
| SEC XBRL + full-text search | Disclosed major customers/suppliers, reverse links (SPLC) | Public API |
| CME Group / ICE | Contract specs & expiry rules (reference table), margin + FedWatch links | Public pages |
| Investing.com | Economic calendar embed; historical CSV downloads imported via `IMP` or `data/imports/` | Widget + CSV import |
| Finviz / Koyfin | Screening & comps cross-checks | Per-ticker links only (no free API; scraping is against their terms) |

## Deploy (about 10 minutes, free)

1. **Create a public repo** on GitHub (public repos get free Pages and unlimited Actions minutes) and add these files.
2. **Turn on Pages:** Settings → Pages → *Build and deployment* → Source: **GitHub Actions**.
3. **Set the SEC contact:** Settings → Secrets and variables → Actions → **Variables** tab → New variable
   `SEC_USER_AGENT` = `Your Name your@email.com` (SEC rejects requests without one).
4. **Optional, for the US release calendar:** get a free key at fred.stlouisfed.org/docs/api/api_key.html and add it under **Secrets** as `FRED_API_KEY`.
5. **Optional, for live tankers on GLOBE:** sign up free at aisstream.io → API Keys, and add it under **Secrets** as `AISSTREAM_API_KEY`.
6. **First run:** Actions → *Update data and deploy* → **Run workflow**. Takes ~2–3 minutes.
7. Open `https://<your-username>.github.io/<repo>/`. On a phone: Share → **Add to Home Screen**.

After that it refreshes itself around 8:15am, 4:45pm and 9:30pm ET on weekdays.

## Customize

Everything the pipeline pulls is in `scripts/config.py`:
- `WATCHLIST`: tickers for SEC filings and financials
- `FRED_SERIES`: add any FRED series id (with optional `yoy` / `diff` transform)
- `FOMC_MEETINGS`: update when the Fed publishes the next year's calendar
- `COT_MARKETS`: CFTC contract codes to track (the code is printed on each market's line in the CFTC report)
- `ECB_SERIES`: any ECB Data Portal series key

**Investing.com history:** download a CSV (instrument → Historical Data → Download) and either open it with `IMP` (stays on that device) or commit it to `data/imports/` (published for every device, and it joins the `CORR` matrix).

Contract specs live in `data/static/futures.json`. Live-widget symbols (ticker tape, overview tabs) are at the top of `assets/app.js`.

## Develop locally

```bash
python scripts/make_demo_data.py            # synthetic data in demo/ (offline UI work)
SEC_USER_AGENT="Name you@x.com" python scripts/fetch_data.py   # real data in data/
python -m http.server 8000                  # open http://localhost:8000
python tests/test_parsers.py                # parser tests (offline)
python scripts/build_preview.py demo        # single-file bundle for sandboxed previews
```

No build step and no dependencies: stdlib Python plus one HTML/CSS/JS front end.

## GLOBE notes

- Chokepoint bubbles are sized by 7-day average daily transits (tankers by default; switch to containers, dry bulk or all vessels) and colored by change vs the same week a year earlier. Data: IMF PortWatch. Cite as "Sources: UN Global Platform; IMF PortWatch".
- Tanker dots come from a 2½-minute listen to AISStream's free terrestrial network on each run. Coverage is dense near coasts and in straits and thin mid-ocean. Ship types arrive in separate static messages, so the pipeline caches them (`data/ship_types.json`) and the tanker count grows over the first few days.
- Supply-chain routes (`scripts/build_routes.py`) are schematic: they show where crude, LNG, container, grain and ore flows go and which chokepoints they pass, not individual voyages or volumes.
- Land outlines: Natural Earth 1:110m via world-atlas (public domain / ISC). Globe rendering: d3 from cdnjs.

## All companies (every SEC-registered ticker)

`DES`, `FA`, `CF`, `OWN`, `SPLC` and `COMP <ticker>` work for any of the ~10,000 tickers on the SEC's company list, not just the watchlist. `scripts/universe.py` builds one file per ticker (`data/u/co/<TICKER>.json`) from the SEC's bulk files, and the page loads a ticker's file when you open it:

| Screen | Source | Refresh |
|---|---|---|
| Profile, filings, financials | `submissions.zip` + `companyfacts.zip` bulk archives | Daily |
| 13F holders | 13F data sets, every CUSIP; CUSIP→ticker from the SEC fails-to-deliver files, issuer names and OpenFIGI | Quarterly |
| Insider trades | Each Form 4's XML, newest first, ~12,000 per run (the first few days backfill 90 days) | Every run |
| 5%+ holders | EDGAR full-index master files (subject + filer) | Daily |
| Subsidiaries | 10-K Exhibit 21, ~700 companies per run | Incremental |
| Supply chain | Financial Statement & Notes data sets: every filer's tagged customer/supplier concentrations, so reverse links ("who sells to Ford") come from the whole market | Monthly |
| Corporate family | GLEIF API, called from the browser | Live |

`COMP <ticker>` lists industry peers by SIC code. `INS` defaults to a market-wide wire of $100k+ open-market insider trades and 13D/13G filings.

These files are served by GitHub Pages but not committed. Their working state is carried between runs with `actions/cache`. If the cache is evicted (after 7 days without a run), the next runs rebuild it. On Cloudflare hosting, deploy the built `data/u/` folder with `wrangler pages deploy` instead of relying on git.

## OWN and SPLC notes

- **OWN** uses the SEC's quarterly 13F data sets, so holdings are as of the last quarter-end that the SEC has published (filed up to 45 days after quarter-end, then compiled quarterly). Only managers with $100M+ in US equities file 13F; non-US funds and retail are invisible. Insider trades (Form 4) and 13D/13G filings update daily. Corporate trees come from GLEIF (entities with LEIs) and the 10-K Exhibit 21 list. If GLEIF matches the wrong entity, pin the LEI in `LEI_OVERRIDES`.
- **SPLC** is built only from relationships companies disclose and tag in XBRL: customers at roughly 10%+ of revenue or receivables, plus voluntary supplier concentrations. Many are anonymized ("Customer A"). Reverse links (who sells to X) come from other filers' disclosures: EDGAR full-text search proposes candidates, and each candidate's own XBRL must confirm the link. It rebuilds weekly. It does not estimate undisclosed relationships the way Bloomberg's SPLC does.

## Notes

- Not investment advice. Data is provided as-is by the sources above. Check anything you act on at the source, especially futures margins and expiries.
- ICE BofA credit spread history on FRED is limited to recent years by ICE's license.
- TradingView widgets require their attribution link to stay visible.

MIT licensed.
