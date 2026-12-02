# PriceWise 0.5.2

Check Hyderabad wholesale tomato prices, calculate the profit on a buyer’s offer, or practise trading an Indian stock on historical prices.

## Run it

Install [Python 3.11 or 3.12](https://www.python.org/downloads/). Unzip the project and open a terminal in the folder with `run.py`.

**Windows**

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe run.py
```

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py
```

Open **http://127.0.0.1:8001**. The website is already built. Press Ctrl+C to stop it. To keep your old local histories, stop the earlier release and copy its `data` folder into this one.

## Try it

- **Seller** → **Open tomato history** loads 1,313 real wholesale reports from Gudumalkapur in Hyderabad. Compare your offer in ₹/kg with the recorded price. Enter your own costs under **Selling plan**. This snapshot covers January 2023 through October 2026. For another product, upload one market and variety at a time. [Telangana market-yard data](https://data.telangana.gov.in/dataset/daily-prices-market-yard-commodities-telangana) · [AGMARKNET](https://data.gov.in/resource/variety-wise-daily-market-prices-data-commodity)
- **Stock research** → choose **TCS**, **Yahoo Finance**, **Daily**, and **2,000 candles**. Download and analyse, then use **Export history** to save the seven-column CSV. Yahoo uses the .NS ticker and unadjusted OHLC. NSE India is also available. Providers can limit requests and intraday history.
- **Forecast** shows the estimate, its historical error range, and the average errors of the model and the last-price benchmark. **Strategy lab** compares after-cost gains and losses on a later test period.
- **Paper replay** → pick a starting date and a rule. Buy one practice share, reveal later bars individually, then sell. Both accounts use the same costs and next-open execution. The chart reveals the rest of the replay window after you sell. This uses the [Backtrader simulator](https://github.com/mementum/backtrader).

## Edit the website

Install Node.js 22, run `npm ci --prefix web`, then launch with `run.py --dev` using the Python from your virtual environment. Open http://127.0.0.1:3000 for automatic reload. Run `npm run build --prefix web` to update the normal launch version.
