# Source and model audit — release 0.5.0

Checks performed for the 21 November 2026 upgrade. The model procedure was fixed before the following current-source comparisons; unfavorable results are retained.

## Source changes found and repaired

The NSE public charting bundle changed from `main.13d684b2.js` to `main.92e2f036.js`. Plain numeric instrument identifiers and minute-valued intraday intervals now returned empty histories. The public client sends base64 of `scripcode-DDMMYYYY` and intraday intervals in **seconds** (five minutes = 300). The connector follows that public request format. No private login token, CAPTCHA bypass or third-party quote feed is used.

The official `EQUITY_L.csv` directory responded and company-name search found **Tata Consultancy Services Limited / TCS-EQ**. Directory data is cached at runtime, not bundled. Charting remains the candle source.

Current charting daily data also contained **conflicting duplicate dates**, often a flat quote alongside a regular-session candle. The app does not average these or arbitrarily choose one. For an affected requested equity date, it retrieves the official NSE EOD archive and retains a charting candle only when one row uniquely matches the EQ archive's OHLC and volume. It records the date, archive URL, archive SHA-256 and matched values. If no unique match or archive is available, the import stops. Identical candles after clock/interval normalization are counted and deduplicated before conflict checks.

This reconciliation was verified for TCS on **24 June 2026** and **9 September 2025** against official UDiFF bhavcopy rows. A full current 1,000-candle TCS daily import reconciled seven conflicting dates. A 500-candle Reliance daily import reconciled eleven. Some older dates use the legacy official bhavcopy format; newer dates use UDiFF. The retained source download is a JSON envelope containing original charting bytes and archive evidence when reconciliation was necessary.

The current five-minute TCS response returned 1,681 raw records. Pre-open/after-session rows were excluded; one identical last-interval snapshot was deduplicated. The normalized 1,000-candle import succeeded. Its last interval was 15:25 IST on 20 November 2026. Clock conventions are explicit, but still require independent authorized-feed reconciliation before production execution.

## Current-source forecast results

Six methods competed. Selection used validation data; final-test results did not change the selection. All runs used the normal 65-epoch maximum with validation early stopping for the NumPy candidate.

| Current source history | Selected on validation | Last-price test MAE | Selected test MAE | Model price eligible? |
|---|---|---:|---:|---|
| TCS daily, 1,000 candles | Last price | ₹33.50 | ₹33.50 | No demonstrated edge |
| Reliance daily, 500 candles | Last price | ₹13.55 | ₹13.55 | No demonstrated edge |
| TCS five-minute, 1,000 candles | Last price | ₹2.85 | ₹2.85 | No demonstrated edge |

On TCS daily, ridge/network/boosted/extra-tree test MAEs were approximately ₹35.58 / ₹36.63 / ₹34.54 / ₹33.86. On Reliance daily, the extra-tree final error was about ₹13.40, but it was **not** selected on validation and was not retroactively promoted after seeing that test. On five-minute TCS, the corresponding errors were ₹3.17 / ₹3.25 / ₹3.03 / ₹2.93. More indicators and models did not establish a reliable edge.

Nominal 90% historical-error-band coverage was about **80.5%**, **87.8%** and **83.9%**, respectively. These results demonstrate under-coverage is possible; the range is not advertised as a guaranteed confidence interval. No “high accuracy” internet checkpoint or profitable-model claim is supplied.

Earlier checks on retained 18 November source snapshots were also rerun with the expanded models, explicitly as older snapshots. TCS daily extra trees was selected but performed about 0.66% worse than last price; the five-minute selected last price. Older snapshots were not substituted for new live downloads or bundled into the app.

## What remains outside these checks

- Not every NSE equity or interval has been individually verified. Source contracts, corporate actions, archives and access can fail. Raw price discontinuities stop analysis and require a verified consistently adjusted CSV; no split adjustment is invented.
- Public snapshots are historical/delayed, not an executable live feed. No broker or real orders are connected. Strategy and paper fills do not replay the order book.
- No genuine six-city long-run seller feed is installed. Product suggestions and physical units do not imply source coverage. Seller scenarios, costs, shelf life and actual inventory require seller evidence.
- Default learning uses only explicitly confirmed storage outcomes for the same product/city/dimension, separating sample from real records. It does not claim that price history reveals spoilage or storage bills.
- A chronological split, small candidate grid and abstention gate are research controls, not certification of professional live-market reliability. Retuning after inspecting holdouts invalidates independent-performance claims.

Official sources: https://charting.nseindia.in/ · https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv · https://www.nseindia.com/all-reports · https://www.nseindia.com/static/market-data/nse-data-policy
