"""Read published NSE equity reports and chart candles, preserving their source bytes."""
import base64
import io
import json
import re
import time
import zipfile
from datetime import timedelta

import numpy as np
import pandas as pd
import requests

from . import data

BASE = 'https://charting.nseindia.in/v1'
SOURCE = 'https://charting.nseindia.in/'
REPORT = 'https://www.nseindia.in/report-detail/eq_security'
REPORT_CSV = 'https://www.nseindia.in/api/historicalOR/generateSecurityWiseHistoricalData'
OHLC = ['open', 'high', 'low', 'close']
IST = 'Asia/Kolkata'


class SourceError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def get(session, url, params):
    try:
        response = session.get(url, params=params, timeout=(6, 22))
        response.raise_for_status()
        return response
    except requests.Timeout as exc:
        raise SourceError('NSE took too long to answer. Try again or open a saved history.', 504) from exc
    except requests.HTTPError as exc:
        code = exc.response.status_code
        if code in (403, 401, 429):
            raise SourceError(f'NSE declined this download (HTTP {code}). Use the official CSV export or try later.', 503) from exc
        raise SourceError(f'NSE returned HTTP {code}. Try again or use a saved history.') from exc
    except requests.RequestException as exc:
        raise SourceError('Could not connect securely to NSE. Check your connection or import its CSV.', 503) from exc


def json_data(response):
    try:
        payload = response.json()
    except ValueError as exc:
        raise SourceError('NSE returned a page instead of chart data. Try again later.') from exc
    if not isinstance(payload, dict) or not payload.get('status'):
        raise SourceError('NSE returned no chart data for this request.')
    return payload.get('data')


def lookup(session, symbol):
    items = json_data(get(session, BASE+'/exchanges/symbolsDynamic', {'symbol': symbol, 'segment': ''}))
    if not isinstance(items, list):
        raise SourceError('The NSE symbol directory returned an unreadable response.')
    exact = [r for r in items if isinstance(r, dict) and r.get('type') in ('Equity', 'Index') and
             str(r.get('symbol', '')).upper() in (symbol, symbol+'-EQ')]
    if len(exact) != 1:
        raise SourceError('No exact NSE equity or index matched. Choose a result from the company search.', 404)
    if not exact[0].get('scripcode'):
        raise SourceError('The NSE directory did not supply a chart identifier.')
    return exact[0]


def daily_report(session, symbol, limit, now):
    # The JSON table is paginated. Its download button returns the full CSV.
    ticker = symbol.removesuffix('-EQ')
    end = now.date()
    frames, sources = [], []
    for _ in range(2):
        needed = limit - sum(len(frame) for frame in frames)
        start = end - timedelta(days=min(1824, 45 + int(needed * 1.65)))
        params = {'from': start.strftime('%d-%m-%Y'), 'to': end.strftime('%d-%m-%Y'),
                  'symbol': ticker, 'type': 'priceVolume', 'series': 'EQ', 'csv': 'true'}
        response = get(session, REPORT_CSV, params)
        sources.append((response.url, response.content))
        try:
            frame = pd.read_csv(io.BytesIO(response.content), dtype=str, encoding='utf-8-sig')
        except (ValueError, UnicodeError) as exc:
            raise SourceError('The NSE daily export could not be read as a CSV.') from exc
        frame.columns = [data.normal_header(c) for c in frame.columns]
        required = ['date', 'symbol', 'series', *OHLC, 'volume']
        if frame.columns.duplicated().any() or not set(required).issubset(frame):
            raise SourceError('NSE did not return the expected daily equity report.')
        if frame.empty:
            break
        if not (frame.symbol.str.strip().eq(ticker) & frame.series.str.strip().eq('EQ')).all():
            raise SourceError('The NSE report contained a different ticker or series.')
        frame = frame[required].copy()
        frame['date'] = pd.to_datetime(frame.date.str.strip(), format='%d-%b-%Y', errors='coerce')
        if frame.date.isna().any() or not frame.date.dt.date.between(start, end).all():
            raise SourceError('The report contained a date outside the requested period.')
        frame['date'] = frame.date.dt.tz_localize(IST).dt.tz_convert('UTC')
        frames.append(frame)
        if sum(len(part) for part in frames) >= limit:
            break
        end = start - timedelta(days=1)
    if not frames:
        raise SourceError('There were no EQ daily reports for this symbol and period.')
    out = pd.concat(frames, ignore_index=True).drop_duplicates().sort_values('date')
    if out.date.duplicated().any():
        raise SourceError('The daily report returned conflicting rows for the same date.')
    return out, sources


def chart_frame(payload):
    if isinstance(payload, dict) and all(key in payload for key in ['t', 'o', 'h', 'l', 'c']):
        payload = {name: payload[key] for key, name in zip('tohlcv', ['time', *OHLC, 'volume']) if key in payload}
    try:
        frame = pd.DataFrame(payload)
        if frame.empty or not {'time', *OHLC}.issubset(frame):
            raise ValueError('missing candles')
        epoch = pd.to_numeric(frame.time, errors='raise')
        # The chart encodes exchange wall time as an epoch. Interpret it in IST.
        stamps = pd.to_datetime(epoch, unit='ms' if epoch.iloc[0] > 1e11 else 's', utc=True)
        frame['stamp'] = stamps.dt.tz_localize(None).dt.tz_localize(IST)
        cols = [*OHLC] + (['volume'] if 'volume' in frame else [])
        frame[cols] = frame[cols].apply(pd.to_numeric, errors='raise')
        return frame[['stamp', *cols]]
    except (ValueError, TypeError, OverflowError) as exc:
        raise SourceError('The NSE candle format changed or the requested interval has no candles.') from exc


def intraday(frame, native, requested, limit, now):
    minute = frame.stamp.dt.hour*60 + frame.stamp.dt.minute
    regular = minute.between(555, 929) & (frame.stamp.dt.dayofweek < 5)
    frame = frame.loc[regular].copy()
    offset = minute.loc[regular]-555
    start = frame.stamp.dt.normalize() + pd.Timedelta(minutes=555)
    frame['date'] = start + pd.to_timedelta(offset // native * native, unit='min')
    frame['bucket'] = start + pd.to_timedelta(offset // requested * requested, unit='min')
    frame = frame[(frame.date + pd.Timedelta(minutes=native)) <= now]
    # Compare only regular, fully elapsed bins. Ignore source duplication outside the window.
    full = ((frame.bucket.dt.hour*60 + frame.bucket.dt.minute + requested) <= 930)
    frame = frame[full & ((frame.bucket + pd.Timedelta(minutes=requested)) <= now)]
    fields = OHLC + (['volume'] if 'volume' in frame else [])
    original = len(frame)
    frame = frame.drop_duplicates(subset=['date', *fields]).sort_values('date')
    identical = original-len(frame)
    conflicts = frame.date.duplicated(keep=False)
    valid = np.isfinite(frame[OHLC]).all(axis=1) & (frame[OHLC] > 0).all(axis=1)
    valid &= (frame.high >= frame[['open','close','low']].max(axis=1)) & (frame.low <= frame[['open','close','high']].min(axis=1))
    if 'volume' in frame:
        valid &= frame.volume.isna() | (np.isfinite(frame.volume) & (frame.volume >= 0))
    invalid_buckets = frame.loc[conflicts | ~valid, 'bucket'].unique()
    available_buckets = frame.bucket.nunique()
    clean = frame[~frame.bucket.isin(invalid_buckets)]
    groups = clean.groupby('bucket', sort=True)
    output = groups.agg(open=('open','first'), high=('high','max'), low=('low','min'), close=('close','last'))
    if 'volume' in clean:
        output['volume'] = groups.volume.sum(min_count=requested // native)
    complete = groups.size() == requested // native
    output = output[complete].tail(limit).rename_axis('date').reset_index()
    if output.empty:
        raise SourceError('NSE returned no complete regular-session candles at this interval. Choose Daily or a shorter interval.')
    output['date'] = output.date.dt.tz_convert('UTC')
    return output, {'native_interval_minutes': native, 'conflicting_buckets_excluded': len(invalid_buckets),
                    'incomplete_or_invalid_buckets': int(available_buckets - complete.sum()),
                    'identical_source_duplicates_removed': identical}


def chart(session, symbol, resolution, limit, now):
    item = lookup(session, symbol)
    daily = resolution == '1D'
    # Assemble longer bars from the same regular-session clock; NSE's larger native
    # intervals have mixed anchors and conflicting terminal revisions.
    native = 1 if resolution == '1' else 5
    identifier = base64.b64encode(f"{item['scripcode']}-{now:%d%m%Y}".encode()).decode()
    params = {'symbol': item['symbol'], 'symbolType': item['type'], 'token': identifier, 'fromDate': 0,
              'toDate': int(time.time())+19800, 'chartType': 'D' if daily else 'I',
              'timeInterval': 1 if daily else native*60}
    response = get(session, BASE+'/charts/symbolHistoricalData', params)
    frame = chart_frame(json_data(response))
    details = {}
    if daily:
        frame['date'] = frame.pop('stamp').dt.normalize().dt.tz_convert('UTC')
        frame = frame.drop_duplicates().sort_values('date')
        frame = frame[frame.date.isin(frame.date.drop_duplicates().tail(limit))]
        if frame.date.duplicated().any():
            if item['type'] != 'Equity':
                raise SourceError('NSE published conflicting daily index candles. Choose a different interval or import a verified export.')
            from .archives import resolve
            try:
                frame, evidence = resolve(frame, item['symbol'])
            except ValueError as exc:
                raise SourceError(str(exc)) from exc
            details['daily_archive_reconciliation'] = evidence
    else:
        frame, details = intraday(frame, native, int(resolution), limit, now)
    return frame, [(SOURCE, response.content)], item, details


def original_bytes(parts, details):
    if len(parts) == 1 and not details.get('daily_archive_reconciliation'):
        return parts[0][1]
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
        for i, (url, raw) in enumerate(parts):
            bundle.writestr(f'source-{i+1}.' + ('json' if url == SOURCE else 'csv'), raw)
        bundle.writestr('sources.json', json.dumps({'urls':[url for url, _ in parts], **details}, default=str))
    return archive.getvalue()


def fetch_official(symbol, resolution='1D', limit=1000):
    symbol = symbol.strip().upper().removeprefix('NSE:')
    if not re.fullmatch(r'[A-Z0-9 &._-]{1,40}', symbol):
        raise ValueError('Enter an NSE ticker such as TCS-EQ.')
    if resolution not in ('1','5','15','30','60','1D'):
        raise ValueError('Choose one of the listed NSE intervals.')
    now = pd.Timestamp.now(tz=IST)
    session = requests.Session()
    details = {}
    try:
        if resolution == '1D' and (symbol.endswith('-EQ') or (' ' not in symbol and 'NIFTY' not in symbol)):
            try:
                frame, parts = daily_report(session, symbol, limit, now)
                item = {'symbol':symbol.removesuffix('-EQ')+'-EQ', 'type':'Equity'}
                publisher = REPORT
            except SourceError as first:
                try:
                    frame, parts, item, details = chart(session, symbol, resolution, limit, now)
                except SourceError as second:
                    if second.status == 404:
                        raise
                    raise SourceError(f'Daily report: {first} Charting: {second}', second.status) from second
                publisher = SOURCE
                details['source_note'] = 'Used NSE Charting because the daily security report was unavailable.'
        else:
            frame, parts, item, details = chart(session, symbol, resolution, limit, now)
            publisher = SOURCE
    finally:
        session.close()
    meta = {'kind':'nse', 'symbol':item['symbol'], 'instrument_type':item['type'], 'resolution':resolution,
            'source':publisher, 'source_verified':True, 'synthetic':False, 'retrieved_at':now.isoformat(),
            'adjustment':'raw', 'requested_count':limit, 'source_urls':[url for url,_ in parts],
            'clock_convention': 'NSE trading dates in IST' if resolution=='1D' else 'Interval starts in IST, 09:15–15:30 regular session. Only complete intervals included.',
            **details}
    frame = frame.sort_values('date').copy()
    frame['date'] = frame.date.map(lambda t:t.isoformat())
    try:
        clean, report = data.parse(frame.to_csv(index=False).encode(), 'nse', meta, check_splits=False)
    except ValueError as exc:
        raise SourceError(f'Could not validate the published NSE history. {exc}') from exc
    clean = clean.tail(limit).reset_index(drop=True)
    # Never train across an unexplained split/bonus-size jump in an unadjusted history.
    breaks = np.flatnonzero(np.log(clean.close).diff().abs().to_numpy() > .4)
    if len(breaks):
        cut = int(breaks[-1])
        clean = clean.iloc[cut:].reset_index(drop=True)
        meta['continuity_cutoff'] = clean.date.iloc[0].isoformat()
        meta['removed_before_price_jump'] = cut
    report['accepted_rows'] = len(clean)
    return meta, clean, report, original_bytes(parts, details)
