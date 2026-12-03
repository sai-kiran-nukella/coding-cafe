"""Download one NSE equity from Yahoo Finance and preserve the exchange-local dates."""
import re

import numpy as np
import pandas as pd
import yfinance as yf

from . import data
from .nse_source import SourceError, IST


def fetch_yahoo(symbol, resolution='1D', limit=2000):
    ticker = symbol.strip().upper().removeprefix('NSE:').removesuffix('.NS').removesuffix('-EQ')
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9&.-]{0,29}', ticker):
        raise ValueError('Enter an NSE equity ticker such as TCS or M&M.')
    interval = '1d' if resolution == '1D' else resolution + 'm'
    period = {'1d': 'max', '1m': '5d', '5m': '1mo', '15m': '1mo', '30m': '1mo', '60m': '3mo'}[interval]
    try:
        bars = yf.download(ticker+'.NS', period=period, interval=interval,
                           auto_adjust=False, progress=False, threads=False, timeout=12)
    except Exception as exc:
        raise SourceError('Yahoo Finance could not complete the download. Try NSE India or upload a CSV.') from exc
    if bars.empty:
        raise SourceError(f'Yahoo Finance returned no candles for {ticker}.NS. Check the ticker or choose NSE India.')
    bars.columns = bars.columns.get_level_values(0).str.lower()
    bars.index.name = 'date'
    bars = bars.reset_index().sort_values('date')
    if interval == '1d':
        bars['date'] = bars.date.dt.date
    bars['symbol'] = ticker+'-EQ'
    raw = bars[['date','open','high','low','close','volume','symbol']].tail(limit+1).to_csv(index=False).encode()
    meta = dict(kind='nse', provider='yahoo', resolution=resolution, symbol=ticker+'-EQ',
                instrument_type='Equity', source='https://finance.yahoo.com/quote/'+ticker+'.NS/history/',
                source_verified=True, synthetic=False, adjustment='raw', requested_count=limit,
                retrieved_at=pd.Timestamp.now(tz=IST).isoformat())
    clean, report = data.parse(raw,'nse',meta,check_splits=False)
    clean = clean.tail(limit).reset_index(drop=True)
    jumps = np.flatnonzero(np.log(clean.close).diff().abs() > .4)
    if len(jumps):
        clean = clean.iloc[int(jumps[-1]):].reset_index(drop=True)
        meta['continuity_cutoff'] = clean.date.iloc[0].isoformat()
    report['accepted_rows'] = len(clean)
    return meta, clean, report, raw
