"""Resolve conflicting daily charting bars only against a matching official EOD row."""
import io,zipfile,hashlib,time
import requests
import numpy as np
import pandas as pd
_CACHE={}

def official_day(day):
 key=pd.Timestamp(day).strftime('%Y-%m-%d')
 if key in _CACHE:return _CACHE[key]
 t=pd.Timestamp(day)
 if t>=pd.Timestamp('2024-07-08'):
  url=f'https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{t:%Y%m%d}_F_0000.csv.zip'
 else:
  url=f'https://nsearchives.nseindia.com/content/historical/EQUITIES/{t:%Y}/{t.strftime("%b").upper()}/cm{t.strftime("%d%b%Y").upper()}bhav.csv.zip'
 try:
  r=requests.get(url,timeout=18);r.raise_for_status()
  if len(r.content)>10_000_000:raise ValueError('Archive too large.')
  z=zipfile.ZipFile(io.BytesIO(r.content));members=[n for n in z.namelist() if n.lower().endswith('.csv')]
  if len(members)!=1 or z.getinfo(members[0]).file_size>40_000_000:raise ValueError('Unexpected archive layout.')
  f=pd.read_csv(z.open(members[0]));f.columns=f.columns.str.strip()
  if 'TckrSymb' in f:
   f=f.rename(columns={'TckrSymb':'symbol','SctySrs':'series','OpnPric':'open','HghPric':'high','LwPric':'low','ClsPric':'close','TtlTradgVol':'volume'})
  else:f=f.rename(columns={'SYMBOL':'symbol','SERIES':'series','OPEN':'open','HIGH':'high','LOW':'low','CLOSE':'close','TOTTRDQTY':'volume'})
  if not {'symbol','series','open','high','low','close','volume'}.issubset(f):raise ValueError('Archive columns changed.')
 except (requests.RequestException,ValueError,zipfile.BadZipFile,KeyError):raise ValueError(f'Conflicting daily bars for {key}; the official EOD archive could not be verified. Import a verified adjusted CSV instead.') from None
 evidence={'date':key,'url':url,'archive_sha256':hashlib.sha256(r.content).hexdigest(),'retrieved_at':pd.Timestamp.now(tz='UTC').isoformat()};_CACHE[key]=(f,evidence)
 # Bounded per-process cache; full exchange archives are not installed in the project.
 if len(_CACHE)>40:_CACHE.pop(next(iter(_CACHE)))
 return f,evidence

def resolve(frame,symbol):
 evidence=[];keep=[]
 for day,g in frame.groupby('date',sort=False):
  if len(g)==1:keep.extend(g.index);continue
  archive,meta=official_day(day.tz_convert('Asia/Kolkata').date());rows=archive[(archive.symbol.astype(str).str.strip()==symbol.removesuffix('-EQ'))&(archive.series.astype(str).str.strip()=='EQ')]
  if len(rows)!=1:raise ValueError('No unique official EQ archive row for '+symbol+' on '+meta['date'])
  row=rows.iloc[0];keys=['open','high','low','close']+(['volume'] if 'volume' in g else [])
  matched=[i for i,r in g.iterrows() if np.allclose(r[keys].to_numpy(float),row[keys].to_numpy(float),rtol=1e-7,atol=.011)]
  if len(matched)!=1:raise ValueError('Conflicting charting candles do not uniquely match the official EOD row on '+meta['date']+'. Use a verified CSV.')
  keep.extend(matched);evidence.append({**meta,'symbol':symbol,'matched_values':{k:float(row[k]) for k in keys},'conflicting_rows':len(g)})
 return frame.loc[keep].copy(),evidence
