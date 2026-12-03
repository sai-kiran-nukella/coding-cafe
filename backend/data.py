import io,re
import numpy as np
import pandas as pd
from . import units
CITIES=['Hyderabad','Delhi','Mumbai','Bengaluru','Chennai','Mohali']
ALIASES={'commodity':'product','modalprice':'price','reportedprice':'price','arrivaldate':'date','timestamp':'date','time':'date','datetime':'date','chclose':'close','chclosingprice':'close','chtottradedqty':'volume','chopeningprice':'open','chtradehighprice':'high','chtradelowprice':'low','chtotttradedqty':'volume','tottrdqty':'volume','tottrdqty':'volume','tradedqty':'volume','totaltradedquantity':'volume','shares':'volume','totaltradedquantity':'volume','chtimestamp':'date','chsymbol':'symbol','tradetime':'date'}
FACTORS={'kg':1,'quintal':100,'qtl':100,'tonne':1000}

ALIASES.update(openprice='open', highprice='high', lowprice='low', closeprice='close', mtimestamp='date', chseries='series')

def normal_header(name):
 key=re.sub('[^a-z0-9]','',name.strip().lower())
 return ALIASES.get(key,key)

def parse(raw,kind,meta,*,check_splits=True):
 if len(raw)>16_000_000:raise ValueError('Choose a CSV under 16 MB.')
 try:f=pd.read_csv(io.BytesIO(raw),dtype=str)
 except Exception as e:raise ValueError('Use a comma-separated CSV with a header.') from e
 original_headers=list(f.columns)
 header_unit=None
 for name in original_headers:
  match=re.search(r'(?:price|rate).*?(?:per|/|\()\s*(kg|kgs|quintal|qtl|tonne|litre|liter|ltr|ml|piece|dozen|gram)\b',name,re.I)
  if match:
   header_unit=units.canonical(match.group(1));f=f.rename(columns={name:'price'})
 if header_unit:meta['header_unit']=header_unit
 f.columns=[normal_header(c) for c in f.columns]
 if f.columns.duplicated().any():raise ValueError('Ambiguous columns. Keep one date, price or OHLC field of each kind.')
 if not meta.get('source','').strip():raise ValueError('Name the publisher/source.')
 if kind=='seller':
  if {'open','close','high','low'}.issubset(f.columns) or 'symbol' in f:raise ValueError('This looks like securities data. Import it in NSE Research, not Seller.')
  if not {'date','price'}.issubset(f):raise ValueError('Seller CSV needs date and price. Optional: arrivals, rainfall, temperature, fuel, demand_index.')
  for col,default in [('city',meta['city']),('product',meta['product']),('market',meta['market']),('variety',meta.get('variety','Not specified')),('grade',meta.get('grade','Not specified')),('basis',meta.get('basis','wholesale'))]:
   if col not in f:f[col]=default
   vals=f[col].fillna('').str.strip().unique()
   if len(vals)!=1 or not str(vals[0]):raise ValueError(f'Filter the CSV to one {col}; do not combine different series.')
   meta[col]=str(vals[0]) if col not in ['city','product','market'] else meta[col]
   if col in ['city','product','market'] and str(vals[0]).casefold()!=str(default).strip().casefold():raise ValueError(f'The CSV {col} differs from your declared {col}.')
  if re.search(r'(-EQ\b|NIFTY|BANKNIFTY|\bSHARES?\b)',meta['product'],re.I):raise ValueError('Securities belong in NSE Research; they cannot be priced per kg.')
  unit,origin=units.detect(f,meta)
  meta.update({'unit':unit,'base_unit':units.base(unit),'unit_source':origin})
  fields=['price']+[c for c in ['arrivals','rainfall','temperature','fuel','demandindex'] if c in f]
 else:
  if not {'date','open','high','low','close'}.issubset(f):raise ValueError('NSE CSV needs date/time, open, high, low, close. Volume is optional.')
  declared=meta['symbol'].upper().removeprefix('NSE:')
  if re.match(r'^NIFTY( |$)|^BANKNIFTY$',declared) and meta.get('instrument_type','Equity')!='Index':raise ValueError('Declare this instrument as an index; an index is not a share.')
  if 'series' in f and f.series.str.strip().str.upper().ne('EQ').any():raise ValueError('Filter to EQ equity series for this edition.')
  if 'symbol' in f and (f.symbol.str.strip().str.upper().str.removeprefix('NSE:').str.removesuffix('-EQ')!=declared.removesuffix('-EQ')).any():raise ValueError('Filter to exactly the declared NSE symbol.')
  meta['symbol']=declared.removesuffix('-EQ')+'-EQ' if meta.get('instrument_type','Equity')=='Equity' else declared
  fields=['open','high','low','close']+(['volume'] if 'volume' in f else [])
 for c in fields:f[c]=pd.to_numeric(f[c].astype(str).str.replace(',','').str.replace('₹','').str.strip(),errors='coerce')
 # Mixed-format dates are parsed independently; ambiguous numeric dates are Indian day-first.
 def date(v):
  try:
   text=str(v).strip()
   if re.fullmatch(r'\d{10}(\.\d+)?',text):return pd.to_datetime(float(text),unit='s',utc=True)
   if re.fullmatch(r'\d{13}',text):return pd.to_datetime(int(text),unit='ms',utc=True)
   t=pd.to_datetime(text,dayfirst=not bool(re.match(r'^\d{4}-',text)),errors='raise')
   return t.tz_localize('Asia/Kolkata').tz_convert('UTC') if t.tzinfo is None else t.tz_convert('UTC')
  except Exception:return pd.NaT
 f['date']=f.date.map(date);required=['price'] if kind=='seller' else ['open','high','low','close']
 valid=f.date.notna()
 for c in required:valid &= np.isfinite(f[c]) & (f[c]>0)
 if kind=='nse':valid &= (f.high>=f[['open','close','low']].max(axis=1))&(f.low<=f[['open','close','high']].min(axis=1))
 bad=int((~valid).sum());f=f.loc[valid].copy()
 if f.empty:raise ValueError('No valid rows. Check dates, positive prices and OHLC consistency.')
 if f.date.duplicated().any():raise ValueError('Duplicate timestamps found. Resolve revisions or duplicates first.')
 f=f.sort_values('date').reset_index(drop=True)
 now=pd.Timestamp.now(tz='UTC');future=f.date>now
 if future.any():raise ValueError('Future-dated observations are not accepted.')
 if kind=='seller':
  f['price']/=units.factor(unit)
  if (f.date.dt.tz_convert('Asia/Kolkata').dt.normalize().duplicated()).any():raise ValueError('Use one seller observation per calendar day.')
  for c in fields[1:]:
   if c!='temperature':f.loc[f[c]<0,c]=np.nan
 else:
  if 'volume' in f and ((f.volume.dropna()<0).any() or not np.isfinite(f.volume.dropna()).all()):raise ValueError('Volume cannot be negative.')
  resolution=meta.get('resolution','1D')
  if resolution!='1D':
   mins=int(resolution);local=f.date.dt.tz_convert('Asia/Kolkata');session=local.dt.hour*60+local.dt.minute
   if ((session<555)|(session>=930)|(local.dt.dayofweek>4)).any():raise ValueError('Intraday candles must be inside the regular NSE session (09:15–15:30 IST).')
   if not np.all((session-555)%mins==0):raise ValueError('Candle timestamps do not align with the declared interval.')
   f=f[(f.date+pd.Timedelta(minutes=mins))<=now].copy()
   if len(f)>1:
    same_day=f.date.dt.tz_convert('Asia/Kolkata').dt.date.eq(f.date.dt.tz_convert('Asia/Kolkata').dt.date.shift())
    gaps=f.date.diff().dt.total_seconds()/60
    if (same_day & (gaps<mins)).any():raise ValueError('Data is more frequent than the declared interval.')
  else:
   local=f.date.dt.tz_convert('Asia/Kolkata');today=now.tz_convert('Asia/Kolkata')
   if today.hour*60+today.minute<930:f=f[local.dt.date!=today.date()]
  if f.empty:raise ValueError('Only incomplete candles were present.')
  if check_splits and meta.get('adjustment')=='raw' and (np.abs(np.log(f.close).diff())>.4).any():raise ValueError('Large price discontinuity detected. Verify corporate actions and supply consistently adjusted OHLC before analysis.')
 f=f.sort_values('date').reset_index(drop=True)
 keep=['date']+fields
 if kind=='nse':f['price']=f.close;keep+=['price']
 return f[keep],{'rejected_rows':bad,'accepted_rows':len(f),'optional_features':[c for c in fields if c not in required],'source_declared':True}

def quality(f,kind):
 n=len(f);local=f.date.dt.tz_convert('Asia/Kolkata');span=(local.iloc[-1]-local.iloc[0]).total_seconds()/86400
 gaps=f.date.diff().dt.total_seconds()/86400;maxgap=float(gaps.max()) if n>1 else 0
 coverage=min(1,local[local.dt.dayofweek<5].dt.date.nunique()/max(1,len(pd.bdate_range(local.iloc[0].date(),local.iloc[-1].date()))))
 reasons=[]
 if n<240:reasons.append(f'{n}/240 observations')
 if kind=='seller' and span+1<365:reasons.append(f'{int(span)+1}/365 calendar days')
 if kind=='seller' and maxgap>14:reasons.append('reporting gap exceeds 14 days')
 if kind=='seller' and coverage<.65:reasons.append('weekday coverage below 65%')
 return {'ready':not reasons,'reasons':reasons,'observations':n,'span_days':round(span,1),'max_gap_days':round(maxgap,2),'weekday_coverage':round(coverage,3),'latest':f.date.iloc[-1].isoformat()}
