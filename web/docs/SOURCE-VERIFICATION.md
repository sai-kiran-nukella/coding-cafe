# PriceWise 0.7 source checks

The included Hyderabad history contains 1,313 daily observations for Common tomatoes at Gudumalkapur from 1 January 2023 through 31 October 2026. It covers 93.8% of weekdays and the largest interval between reports is five days. Twelve unusable source rows were excluded. Source hashes and the matching yard, commodity and variety codes are in [the manifest](../examples/source-record.json). A source check on 1 December 2026 found no newer monthly report in the catalogue. [Telangana Open Data](https://data.telangana.gov.in/dataset/daily-prices-market-yard-commodities-telangana)

The stock screen reads the daily security-wise EQ CSV and checks its ticker, dates, price range and volume. In the local app, saved histories open from the Analysis tools library. The hosted chart can also open an NSE export directly in the browser. [Official NSE daily export](https://www.nseindia.in/report-detail/eq_security)

On the new tomato history, the one-day neural-network test averaged ₹1.263/kg absolute error. Repeating the last reported price averaged ₹1.258/kg. The forecast did not pass the decision threshold.
