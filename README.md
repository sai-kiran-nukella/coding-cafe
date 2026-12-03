# PriceWise

PriceWise helps a seller answer “Where would this lot earn more?” Choose a vegetable and compare Telangana wholesale markets on a shared reporting date. Enter the lot size, production cost and travel costs to see how the ranking changes. A second workspace lets you download Indian stock prices, test a price forecast and practise trading against a historical rule.

## Run from a fresh clone

Use Python **3.12** (minimum). Open a terminal in the cloned folder containing `run.py` and `requirements.txt`. The release includes the built website in `web/dist/`. The first install needs an internet connection.

**Windows (PowerShell)**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

**macOS or Linux**

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 run.py
```

Open **http://127.0.0.1:8001**. Press Ctrl+C in the terminal to stop. If the terminal says “Build first”, install Node.js 22 and run these commands in the same folder, then repeat the launch command.

```sh
npm ci --prefix web
npm run build --prefix web
```

The bundled demo needs no API key or environment variables. Saved histories and results use SQLite at `data/pricewise.sqlite3`. To use a different file, set the optional `PRICEWISE_DB` environment variable to its path before starting.

## Try a two-minute demo

1. Open **Seller** and choose **Brinjal**. The workbook data loads automatically. On 28 November 2026, Hyderabad and Warangal both reported ₹22.50/kg. For 100 kg, enter ₹400 for the Hyderabad trip and ₹100 for Warangal. With the same production cost, Warangal leaves ₹300 more than Hyderabad. The comparison uses quantity × reported price − lot cost − market-specific charges.
2. Open **Stock research**, select TCS, choose Yahoo Finance and daily prices, and download the history. In **Strategy lab**, run the Backtrader example to see dated trades and profit after fees. In **Forecast**, compare the model’s average miss in rupees with repeating the last price. Stock downloads require internet access. An existing stock CSV can also be imported.

## Run the Python tests

From the project root, use the Python in the virtual environment.

```powershell
# Windows
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

```sh
# macOS or Linux
.venv/bin/python -m unittest discover -s tests
```

The suite covers input validation, profit calculations, forecasting on ordered data, and trade timing and costs.

## Where things live

| Path | Purpose |
| --- | --- |
| `run.py`, `backend/app.py` | Start the server, serve the website and handle its API requests. |
| `backend/data.py`, `units.py`, `economics.py`, `store.py` (all under `backend/`) | Validate histories, convert units, calculate selling outcomes and save records. |
| `backend/forecast.py`, `backend/nn.py` | Build forecasting inputs, fit models and score them on later prices. |
| `backend/nse_source.py`, `backend/yahoo_source.py`, `backend/research.py`, `backend/replay.py` | Retrieve stock prices, compare trading rules and simulate orders. |
| `examples/`, `scripts/prepare_markets.py` | Original workbook and script that builds the seller catalogue. |
| `web/public/markets.json`, `web/public/yard.js`, `web/src/` | Prepared market data, seller comparison and the rest of the interface. |
| `tests/` | Python regression tests. |

## Limits

The database has been constricted to the Telangana Vegetable market(2025-26). This has been done because, it is one of the few sources which is consistent with the idea of the project, and matches the requirements for how the data needs to be. 
The forecast feature in both of the sections is not completely accurate, and it needs more data, from different perspectives, to get onto an accurate prediciton path. 

## Credits

- The seller workbook is a filtered extract supplied for this project from Telangana’s market-yard reports. [Telangana Open Data](https://data.telangana.gov.in/dataset/daily-prices-market-yard-commodities-telangana)
- Stock history comes from NSE or Yahoo Finance via yfinance. [NSE reports](https://www.nseindia.in/report-detail/eq_security) · [yfinance](https://github.com/ranaroussi/yfinance)
- The stock workspace uses Backtrader’s simulator and its 10/30 moving-average crossover strategy. [Upstream strategy](https://github.com/mementum/backtrader/blob/master/backtrader/strategies/sma_crossover.py)
- FastAPI and Uvicorn serve the app. pandas, NumPy and scikit-learn support analysis. Vite builds the frontend. The optional workbook preparation script also uses openpyxl.
