import base64,hashlib,json,math,os
from pathlib import Path
from typing import Literal
import pandas as pd
import numpy as np
from fastapi import FastAPI,UploadFile,File,Form,HTTPException
from fastapi.responses import FileResponse,Response,JSONResponse
from pydantic import BaseModel,Field,ConfigDict,field_validator
from . import store,data,forecast,economics,nse,units,inspection,defaults as default_engine

app=FastAPI(title='PriceWise local API',version='0.5.4')

@app.exception_handler(nse.SourceError)
async def nse_failure(request, exc):
 import logging
 logging.getLogger('uvicorn.error').warning('NSE source request: %s', exc)
 return JSONResponse({'detail':str(exc)},status_code=exc.status)

@app.exception_handler(ValueError)
async def invalid(request,exc):return JSONResponse({'detail':str(exc)},status_code=422)

def clean(value):
 if isinstance(value,dict):return {k:clean(v) for k,v in value.items()}
 if isinstance(value,list):return [clean(v) for v in value]
 if isinstance(value,(np.floating,float)):return float(value) if math.isfinite(value) else None
 if isinstance(value,(np.integer,)):return int(value)
 if isinstance(value,pd.Timestamp):return value.isoformat()
 return value

def summary(d):return {k:v for k,v in d.items() if k not in ['rows','raw_base64']}
def load(id):
 d=store.get('datasets',id);f=store.frame(d);f.attrs['resolution']=d.get('resolution','1D');return d,f

def market_history(saved):
 frame=store.frame(store.get('datasets',saved['id']))
 frame['date']=frame.date.dt.tz_convert('Asia/Kolkata').dt.strftime('%Y-%m-%d')
 columns=['date','price','arrivals'] if saved['kind']=='seller' else ['date','open','high','low','close','volume']
 result={'id':saved['id'],'source':saved.get('source_url',saved['source']),
         'rows':json.loads(frame[[c for c in columns if c in frame]].to_json(orient='records'))}
 if saved['kind']=='seller':
  result['checked_at']=saved.get('source_checked_at',saved['retrieved_at'])
 else:
  result['symbol']=saved['symbol']
  result['note']=f"The exchange supplied {len(frame)} usable daily reports." if len(frame)<600 else ''
 return result

@app.get('/api/market/seller')
def market_seller():
 from . import seller_feed
 try:
  return market_history(seller_feed.seed())
 except seller_feed.SourceUnavailable as exc:
  raise HTTPException(503,str(exc)) from exc

@app.post('/api/market/seller/refresh')
def market_seller_refresh():
 from . import seller_feed
 try:
  return market_history(seller_feed.refresh())
 except seller_feed.SourceUnavailable as exc:
  raise HTTPException(503,str(exc)) from exc

@app.get('/api/market/search')
def market_search(q: str):
 return nse.search(q)

@app.get('/api/market/stock')
def market_stock(symbol: str):
 if not symbol or not symbol.strip():
  raise ValueError('Enter an NSE equity symbol such as TCS.')
 result=official(SourceRequest(symbol=symbol,resolution='1D',limit=600))
 if result['instrument_type']!='Equity':
  raise ValueError('Choose an NSE equity for this view.')
 return market_history(result)

@app.get('/api/health')
def health():return {'ok':True,'version':'0.5.4','storage':'SQLite','live_orders':False}
@app.get('/api/state')
def state():return {'datasets':[summary(d) for d in store.all_rows('datasets')],'sales':store.all_rows('sales'),'paper':wallet(),'cities':data.CITIES,'products':units.PRODUCTS,'popular_stocks':nse.POPULAR}

@app.post('/api/inspect')
async def inspect_file(file:UploadFile=File(...),kind:str=Form('seller'),product:str=Form('')):
 if kind not in ['seller','nse']:raise ValueError('Choose Seller or Stock research.')
 return inspection.inspect(await file.read(16_000_001),kind,product)

@app.get('/api/nse/search')
def search_symbols(q:str):return nse.search(q)

@app.get('/api/nse/shortlist')
def shortlist():
 results=[]
 for d in store.all_rows('datasets'):
  if d['kind']!='nse' or d.get('synthetic') or d.get('instrument_type')=='Index':continue
  if any(r['symbol']==d['symbol'] for r in results):continue
  _,f=load(d['id']);runs=[r for r in store.all_rows('runs') if r.get('dataset_id')==d['id'] and r.get('type')=='forecast'];r=runs[0] if runs else None
  if not r:continue
  age=(pd.Timestamp.now(tz='UTC')-f.date.iloc[-1]).total_seconds();fresh=age<=(7*86400 if d.get('resolution')=='1D' else int(d['resolution'])*180)
  liquidity=float((f.close*f.volume).tail(20).median()) if 'volume' in f else None
  results.append({'symbol':d['symbol'],'dataset_id':d['id'],'resolution':d['resolution'],'skill':r['skill'],'coverage':r['coverage'],'qualified':bool(r.get('actionable') and fresh),'median_bar_turnover':liquidity,'latest':f.date.iloc[-1].isoformat()})
 results.sort(key=lambda r:(r['qualified'],r['skill'],r['median_bar_turnover'] or 0),reverse=True)
 return clean({'results':results,'scope':'Only your saved, non-synthetic equities; different horizons/intervals are not directly comparable. A research shortlist, not a market-wide buy recommendation.'})

@app.post('/api/import')
async def import_file(file:UploadFile=File(...),metadata:str=Form(...)):
 try:m=json.loads(metadata)
 except Exception:raise ValueError('Invalid import metadata.')
 if not isinstance(m,dict):raise ValueError('Import metadata must be an object.')
 if m.get('kind') not in ['seller','nse']:raise ValueError('Choose Seller or NSE Research.')
 if m['kind']=='seller' and m.get('city') not in data.CITIES:raise ValueError('Choose a supported city.')
 for k in (['city','product','market','source'] if m['kind']=='seller' else ['symbol','resolution','source']):
  if not isinstance(m.get(k),str) or not m[k].strip():raise ValueError(f'Enter {k}.')
 m={k:m[k] for k in ['kind','city','product','market','variety','grade','basis','unit','source','symbol','resolution','adjustment','synthetic','instrument_type'] if k in m}
 if m['kind']=='nse':
  m['symbol']=m['symbol'].strip().upper()
  m.setdefault('adjustment','raw');m.setdefault('instrument_type','Index' if 'NIFTY' in m['symbol'].upper() else 'Equity')
  if m['adjustment'] not in ['raw','adjusted'] or m['instrument_type'] not in ['Equity','Index']:raise ValueError('Declare equity/index and raw/adjusted prices.')
 if m['kind']=='nse' and m['resolution'] not in ['1','5','15','30','60','1D']:raise ValueError('Choose a supported interval.')
 raw=await file.read(16_000_001)
 text=' '.join(str(m.get(k,'')) for k in ['source','product'])
 import re
 m['synthetic']=bool(m.get('synthetic')) or bool(re.search(r'\b(synthetic|demo|test fixture)\b',text,re.I))
 frame,q=data.parse(raw,m['kind'],m);m.update(q);m['source_verified']=False;m['retrieved_at']=pd.Timestamp.now(tz='UTC').isoformat();m['filename']=file.filename;m['quality']=data.quality(frame,m['kind']);m['raw_base64']=base64.b64encode(raw).decode()
 result=store.dataset(m,frame,raw);return summary(result)

class SourceRequest(BaseModel):
 provider:Literal['nse','yahoo']='nse'
 symbol:str=Field(default='TCS-EQ',min_length=1,max_length=40)
 resolution:Literal['1','5','15','30','60','1D']='1D'
 limit:int=Field(default=1000,ge=240,le=2000)
 @field_validator('resolution',mode='before')
 @classmethod
 def normalize_interval(cls,value):
  text=str(value).strip().lower()
  if text in ('d','1d','daily','day'):return '1D'
  return text.removesuffix('minutes').removesuffix('min').removesuffix('m').strip()
@app.post('/api/nse/fetch')
def official(p:SourceRequest):
 if p.provider=='yahoo':
  from .yahoo_source import fetch_yahoo
  m,f,q,raw=fetch_yahoo(p.symbol,p.resolution,p.limit)
 else:
  m,f,q,raw=nse.fetch_official(p.symbol,p.resolution,p.limit)
 m.update(q);m['quality']=data.quality(f,'nse');m['raw_base64']=base64.b64encode(raw).decode();return summary(store.dataset(m,f,raw))

@app.get('/api/sample/seller')
def sample_history(product:str='Tomato'):
 if product not in [p['name'] for p in units.PRODUCTS]:raise ValueError('Choose a sample product from the catalogue.')
 import io,csv
 stream=io.StringIO();writer=csv.writer(stream);writer.writerow(['date','price','city','product','market','variety','grade','basis','unit','arrivals','rainfall','temperature','source'])
 end=pd.Timestamp.now(tz='Asia/Kolkata').normalize()-pd.Timedelta(days=1);dates=pd.date_range(end=end,periods=1096,freq='D');rng=np.random.default_rng(731)
 typical={'Milk':58,'Eggs':72,'Rice':42,'Wheat':28,'Onion':30,'Potato':24,'Tomato':28}[product];unit=units.product_hint(product)
 noise=0
 for i,t in enumerate(dates):
  season=np.sin(2*np.pi*t.dayofyear/365.25);noise=.75*noise+rng.normal(0,.025);shock=.55*np.exp(-((i-700)/25)**2);arrivals=max(20,150-30*season+rng.normal(0,10));rain=max(0,8+9*season+rng.normal(0,5));price=typical*(1+.18*season+shock+noise+.00008*i)
  writer.writerow([t.strftime('%Y-%m-%d'),round(max(1,price),2),'Hyderabad',product,'Synthetic Hyderabad market','Local','A','wholesale',unit,round(arrivals,1),round(rain,1),round(28+4*season,1),'Synthetic learning fixture'])
 return Response(stream.getvalue(),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="PriceWise-{product}-SYNTHETIC.csv"'})

@app.get('/api/templates/{kind}')
def template(kind:str):
 if kind not in ['seller','nse']:raise ValueError('Unknown template.')
 header='date,price,city,product,market,variety,grade,basis,unit,arrivals,rainfall,temperature,fuel,demand_index\n' if kind=='seller' else 'date,open,high,low,close,volume,symbol\n'
 return Response(header,media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="pricewise-{kind}-template.csv"'})

@app.get('/api/datasets/{id}')
def dataset_info(id:str):
 d,f=load(id);runs=[r for r in store.all_rows('runs') if r['dataset_id']==id]
 last_forecast=next((r.copy() for r in runs if r['type']=='forecast'),None)
 if last_forecast:
  if last_forecast.get('model_version')!=forecast.VERSION:
   last_forecast['actionable']=False
   last_forecast['reasons']=[*last_forecast.get('reasons',[]),'Saved result from an earlier model. Evaluate again to use the current version.']
  age=(pd.Timestamp.now(tz='UTC')-f.date.iloc[-1]).total_seconds();limit=7*86400 if d['kind']=='seller' or d.get('resolution','1D')=='1D' else int(d['resolution'])*60*3
  if age>limit:
   last_forecast['actionable']=False
   if 'Latest source observation is now stale.' not in last_forecast['reasons']:last_forecast['reasons']=[*last_forecast['reasons'],'Latest source observation is now stale.']
 return {**summary(d),'rows':clean(json.loads(f.tail(600).to_json(orient='records',date_format='iso'))),'forecast':last_forecast,'strategy':next((r for r in runs if r['type']=='strategy'),None)}
@app.get('/api/datasets/{id}/export')
def export(id:str):
 d,f=load(id)
 if d['kind']=='nse':
  import re
  daily=d.get('resolution','1D')=='1D'
  f['date']=f.date.dt.tz_convert('Asia/Kolkata').map(lambda t:t.date().isoformat() if daily else t.isoformat())
  f['symbol']=d['symbol']
  if 'volume' not in f:f['volume']=None
  symbol=re.sub(r'[^A-Z0-9&.-]','_',d['symbol'].removesuffix('-EQ'))
  filename=f"{symbol}_{'daily' if daily else d['resolution']+'min'}_{len(f)}.csv"
  return Response(f[['date','open','high','low','close','volume','symbol']].to_csv(index=False),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="{filename}"'})
 return Response(f.to_csv(index=False),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="pricewise-normalized-history.csv"'})
@app.get('/api/datasets/{id}/source')
def export_source(id:str):
 d,_=load(id);return Response(base64.b64decode(d['raw_base64']),media_type='application/octet-stream',headers={'Content-Disposition':'attachment; filename="pricewise-source-response.bin"'})

class ForecastRequest(BaseModel):
 dataset_id:str
 horizon:int=Field(default=1,ge=1,le=20)
 force:bool=False
@app.post('/api/forecast')
def run_forecast(p:ForecastRequest):
 d,f=load(p.dataset_id);q=data.quality(f,d['kind'])
 if not q['ready']:raise ValueError('History is not ready: '+', '.join(q['reasons']))
 if not p.force:
  cached=next((r.copy() for r in store.all_rows('runs') if r.get('dataset_id')==d['id'] and r.get('type')=='forecast' and r.get('horizon')==p.horizon and r.get('model_version')==forecast.VERSION and r.get('fingerprint')==d['fingerprint']),None)
  if cached:
   age=(pd.Timestamp.now(tz='UTC')-f.date.iloc[-1]).total_seconds();fresh=age<=(7*86400 if d['kind']=='seller' or d.get('resolution','1D')=='1D' else int(d['resolution'])*180)
   cached['actionable']=cached.get('skill',0)>=.05 and cached['selected']!='Last price' and fresh and not d.get('synthetic',False) and cached.get('forecast',{}).get('target_weekday_supported',True)
   if not fresh and 'Latest source observation is now stale.' not in cached['reasons']:cached['reasons']=[*cached['reasons'],'Latest source observation is now stale.']
   return {**cached,'cached':True}
 result=forecast.analyze(f,d['kind'],p.horizon,d.get('synthetic',False));result.update({'type':'forecast','dataset_id':p.dataset_id,'fingerprint':d['fingerprint'],'created_at':pd.Timestamp.now(tz='UTC').isoformat()});return store.save('runs',clean(result))

@app.get('/api/nse/{id}/indicators')
def indicator_data(id:str,fast:int=20,slow:int=50):
 d,f=load(id)
 if d['kind']!='nse':raise ValueError('Select an NSE candle dataset.')
 if not 2<=fast<slow<=250:raise ValueError('Invalid EMA periods.')
 out=nse.indicators(f,fast,slow)
 return {'rows':json.loads(out.tail(400).to_json(orient='records',date_format='iso')),'latest':clean(out.iloc[-1].to_dict())}
class StrategyParams(BaseModel):
 model_config=ConfigDict(allow_inf_nan=False,extra='forbid')
 strategy:Literal['ema','breakout','rsi']='ema'
 fast:int=Field(default=10,ge=2,le=249)
 slow:int=Field(default=50,ge=3,le=250)
 capital:float=Field(default=100000,gt=0,le=1e10)
 risk_pct:float=Field(default=.5,gt=0,le=2)
 stop_atr:float=Field(default=2,gt=0,le=10)
 target_atr:float=Field(default=3,gt=0,le=20)
 fee:float=Field(default=20,ge=0,le=10000)
 cost_bps:float=Field(default=10,ge=0,le=100)
 slippage_bps:float=Field(default=5,ge=0,le=100)
 trend_period:Literal[0,50,100,200]=0
 rsi_max:float=Field(default=100,ge=30,le=100)
 volume_min:float=Field(default=0,ge=0,le=10)
class StrategyRequest(BaseModel):
 dataset_id:str
 params:StrategyParams=Field(default_factory=StrategyParams)
@app.post('/api/nse/backtest')
def strategy(p:StrategyRequest):
 d,f=load(p.dataset_id)
 if d['kind']!='nse':raise ValueError('Use an NSE dataset for trading analysis.')
 if d.get('instrument_type')=='Index':raise ValueError('Indices can be charted and forecast, but are not directly tradable securities. Import an equity for execution tests.')
 result=nse.backtest(f,p.params.model_dump());result.update({'type':'strategy','dataset_id':p.dataset_id,'fingerprint':d['fingerprint'],'created_at':pd.Timestamp.now(tz='UTC').isoformat()});return store.save('runs',clean(result))

@app.post('/api/nse/compare')
def research_comparison(p: StrategyRequest):
 from .research import compare
 d,f=load(p.dataset_id)
 if d['kind']!='nse' or d.get('instrument_type')!='Equity':
  raise ValueError('Choose an equity for a paper strategy comparison.')
 return clean(compare(f,p.params.model_dump()))

@app.post('/api/nse/optimize')
def optimize_strategy(p:StrategyRequest):
 d,f=load(p.dataset_id)
 if d['kind']!='nse' or d.get('instrument_type')=='Index':raise ValueError('Select an NSE equity history.')
 result=nse.optimize(f,p.params.model_dump());result.update({'type':'strategy','dataset_id':p.dataset_id,'fingerprint':d['fingerprint'],'created_at':pd.Timestamp.now(tz='UTC').isoformat()});return store.save('runs',clean(result))

class SellerRequest(BaseModel):
 model_config=ConfigDict(allow_inf_nan=False)
 dataset_id:str|None=None
 forecast_id:str|None=None
 use_model:bool=False
 quantity:float=Field(gt=0)
 unit:Literal['kg','gram','quintal','tonne','litre','ml','piece','dozen']='kg'
 cost:float=Field(ge=0)
 price:float=Field(ge=0)
 transport:float=Field(default=0,ge=0)
 fee:float=Field(default=0,ge=0)
 other:float=Field(default=0,ge=0)
 lost:float=Field(default=0,ge=0)
 future_price:float|None=Field(default=None,ge=0)
 future_lost:float=Field(default=0,ge=0)
 days:int=Field(default=3,ge=0,le=365)
 shelf:int=Field(default=7,ge=0,le=365)
 storage:float=Field(default=0,ge=0)
 cash_today:bool=False
 second_price:float|None=Field(default=None,ge=0)
 second_transport:float=Field(default=0,ge=0)
 second_fee:float|None=Field(default=None,ge=0)
 second_other:float|None=Field(default=None,ge=0)
@app.post('/api/seller/now')
def seller_now(p:SellerRequest):
 if p.dataset_id:
  d,_=load(p.dataset_id)
  if d['kind']!='seller':raise ValueError('Use a seller dataset.')
  if units.base(p.unit)!=d.get('base_unit','kg'):raise ValueError('Quantity unit must match the history’s dimension.')
 now=economics.proceeds(p.quantity,p.unit,p.cost,p.price,p.transport,p.fee,p.other,p.lost)
 out={'now':now}
 if p.second_price is not None:
  out['second']=economics.proceeds(p.quantity,p.unit,p.cost,p.second_price,p.second_transport,p.second_fee if p.second_fee is not None else p.fee,p.second_other if p.second_other is not None else p.other,p.lost)
  out['second_difference']=out['second']['profit']-now['profit']
 return out

@app.post('/api/seller/compare')
def seller_compare(p:SellerRequest):
 run=None
 if p.dataset_id:
  d,f=load(p.dataset_id)
  if d['kind']!='seller':raise ValueError('An equity cannot be used as seller stock.')
  if units.base(p.unit)!=d.get('base_unit','kg'):raise ValueError('Quantity unit must match the history’s dimension.')
 if p.use_model:
  if not p.dataset_id or not p.forecast_id:raise ValueError('Select a saved seller forecast.')
  run=store.get('runs',p.forecast_id)
  if run.get('model_version')!=forecast.VERSION:raise ValueError('Evaluate this history with the current model first.')
  if run['dataset_id']!=p.dataset_id:raise ValueError('Forecast belongs to a different history.')
  if run.get('fingerprint')!=d['fingerprint']:raise ValueError('Forecast is from a different data vintage.')
  if (pd.Timestamp.now(tz='UTC')-f.date.iloc[-1]).total_seconds()>7*86400:raise ValueError('Source history is stale; a current model price cannot be used.')
 out=economics.comparison(p.model_dump(),run)
 if p.second_price is not None:
  out['second']=economics.proceeds(p.quantity,p.unit,p.cost,p.second_price,p.second_transport,p.second_fee if p.second_fee is not None else p.fee,p.second_other if p.second_other is not None else p.other,p.lost)
  out['second_difference']=out['second']['profit']-out['now']['profit']
 return out

class SaleRequest(BaseModel):
 inputs:SellerRequest
 buyer:str=Field(min_length=1,max_length=100)
 stock:str=Field(min_length=1,max_length=100)
 city:str
 date:str
 note:str=Field(default='',max_length=1000)
 storage_observation:dict|None=None
@app.post('/api/sales')
def record_sale(p:SaleRequest):
 try:date=pd.Timestamp(p.date).date()
 except Exception:raise ValueError('Use a valid sale date.')
 if date>pd.Timestamp.now(tz='Asia/Kolkata').date():raise ValueError('A completed sale cannot be in the future.')
 if p.city not in data.CITIES:raise ValueError('Choose a supported city.')
 r=p.inputs;is_sample=False
 if r.dataset_id:
  d,_=load(r.dataset_id)
  is_sample=bool(d.get('synthetic',False))
  if d['kind']!='seller' or units.base(r.unit)!=d.get('base_unit','kg'):raise ValueError('Sale and seller history have different units or asset types.')
 result=economics.proceeds(r.quantity,r.unit,r.cost,r.price,r.transport,r.fee,r.other,r.lost)
 observation=p.storage_observation
 if observation:
  try:
   days=float(observation['days']);total=float(observation['cost_total']);lost=float(observation['lost'])
   if not all(math.isfinite(v) for v in [days,total,lost]) or days<=0 or days>365 or total<0 or lost<0 or lost>r.quantity*units.factor(r.unit):raise ValueError()
   observation={'days':days,'cost_total':total,'lost':lost}
  except (KeyError,TypeError,ValueError):raise ValueError('Confirmed storage outcomes need positive days, actual total cost and valid absolute stock loss.')
 return store.save('sales',{'synthetic':is_sample,'storage_observation':observation,'buyer':p.buyer.strip(),'stock':p.stock.strip(),'city':p.city,'date':str(date),'note':p.note,'inputs':r.model_dump(),'result':result})

@app.get('/api/datasets/{id}/defaults')
def defaults(id:str):
 d,f=load(id)
 if d['kind']!='seller':raise ValueError('Use seller defaults only for commodities.')
 return clean(default_engine.suggest(d,f,store.all_rows('sales')))

def wallet(connection=None):
 cash=100000.;positions={}
 rows=store.all_rows('paper') if connection is None else [json.loads(r[0]) for r in connection.execute('SELECT payload FROM pw_paper ORDER BY created DESC')]
 events=list(reversed(rows))
 for e in events:
  cash+=e['cash_change'];p=positions.setdefault(e['symbol'],{'qty':0,'cost':0.})
  if e['side']=='buy':p['qty']+=e['qty'];p['cost']+=-e['cash_change']
  else:
   old=p['qty'];p['cost']*=max(0,old-e['qty'])/old if old else 0;p['qty']-=e['qty']
 return {'initial_cash':100000,'cash':round(cash,2),'positions':positions,'events':list(reversed(events)),'mode':'Paper ledger at saved-candle prices. Not connected to any broker.'}
class PaperRequest(BaseModel):
 model_config=ConfigDict(allow_inf_nan=False)
 dataset_id:str
 side:Literal['buy','sell']
 qty:int=Field(gt=0,le=1000000)
 fee:float=Field(default=20,ge=0,le=10000)
 cost_bps:float=Field(default=10,ge=0,le=100)
 slippage_bps:float=Field(default=5,ge=0,le=100)
def paper_locked(p:PaperRequest,connection):
 d,f=load(p.dataset_id)
 if d['kind']!='nse' or d.get('instrument_type')=='Index':raise ValueError('Paper orders require an equity, not an index or commodity.')
 price=float(f.close.iloc[-1])*(1+(p.slippage_bps/10000)*(1 if p.side=='buy' else -1));fees=p.fee+price*p.qty*p.cost_bps/10000;state=wallet(connection);symbol=d['symbol'];held=state['positions'].get(symbol,{'qty':0,'cost':0})
 delta=-(price*p.qty+fees) if p.side=='buy' else price*p.qty-fees
 if state['cash']+delta<0:raise ValueError('Insufficient paper cash. No leverage is available.')
 if p.side=='sell' and held['qty']<p.qty:raise ValueError('Insufficient paper holdings. Short selling is not enabled.')
 pnl=(price*p.qty-fees-held['cost']/held['qty']*p.qty) if p.side=='sell' else None
 store.save('paper',{'dataset_id':p.dataset_id,'symbol':symbol,'side':p.side,'qty':p.qty,'price':price,'fees':fees,'cash_change':delta,'realized_pnl':pnl,'quote_time':f.date.iloc[-1].isoformat(),'simulated_at':pd.Timestamp.now(tz='UTC').isoformat(),'synthetic':d.get('synthetic',False)},connection=connection)
 return wallet(connection)

@app.post('/api/paper')
def paper(p:PaperRequest):
 with store.db() as connection:
  connection.execute('BEGIN IMMEDIATE')
  return paper_locked(p,connection)

@app.get('/api/runs/{id}/export')
def export_run(id:str):return Response(json.dumps(store.get('runs',id),indent=2),media_type='application/json',headers={'Content-Disposition':'attachment; filename="pricewise-analysis.json"'})
@app.get('/api/export/{kind}')
def export_records(kind:str):
 if kind not in ['sales','paper','runs']:raise ValueError('Unknown record type.')
 return Response(json.dumps(store.all_rows(kind),indent=2),media_type='application/json',headers={'Content-Disposition':f'attachment; filename="pricewise-{kind}.json"'})

class ReplayRequest(BaseModel):
 dataset_id:str
 buy_index:int=Field(ge=0)
 sell_index:int=Field(gt=0)
 rule:Literal['cross','trend','breakout','pullback']
 fee:float=Field(default=20,ge=0,le=10000)
 cost_bps:float=Field(default=10,ge=0,le=100)
 slippage_bps:float=Field(default=5,ge=0,le=100)

@app.post('/api/nse/replay')
def paper_replay(p:ReplayRequest):
 from .replay import compare_replay
 d,f=load(p.dataset_id)
 if d['kind']!='nse' or d.get('instrument_type')!='Equity':raise ValueError('Choose an equity history for replay.')
 return clean(compare_replay(f,p.buy_index,p.sell_index,p.rule,fee=p.fee,cost_bps=p.cost_bps,slippage_bps=p.slippage_bps))

class YardSelection(BaseModel):
 market:str
 item:str

@app.post('/api/yard/open')
def open_yard(selection:YardSelection):
 catalogue=json.loads((STATIC/'markets.json').read_text())
 series=next((s for s in catalogue if (s['market'],s['item'])==(selection.market,selection.item)),None)
 if not series:raise ValueError('Choose an available market and commodity.')
 f=pd.DataFrame(series['rows'],columns=['date','price','arrivals'])
 raw=f.to_csv(index=False).encode()
 meta=dict(kind='seller',city=selection.market,market=selection.market,product=selection.item,variety=series['variety'],grade='Not reported',basis='wholesale',unit='kg',base_unit='kg',source='User-supplied Telangana market yard workbook',synthetic=False,source_verified=False,retrieved_at=pd.Timestamp.now(tz='UTC').isoformat())
 frame,checks=data.parse(raw,'seller',meta)
 meta.update(checks,quality=data.quality(frame,'seller'),raw_base64=base64.b64encode(raw).decode())
 return summary(store.dataset(meta,frame,raw))

STATIC=Path(__file__).resolve().parents[1]/'web'/'dist'
@app.get('/{path:path}')
def frontend(path:str):
 path=path or 'index.html';candidate=(STATIC/path).resolve()
 if not candidate.is_relative_to(STATIC.resolve()) or not candidate.is_file():raise HTTPException(404,'Not found. Build the frontend first: cd web && npm run build')
 return FileResponse(candidate)
