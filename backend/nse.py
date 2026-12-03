import time,re,json,base64
import requests
import pandas as pd
import numpy as np
from .nse_source import BASE, SOURCE, SourceError, fetch_official

def wilder(values,period=14):
 result=pd.Series(np.nan,index=values.index,dtype=float);positions=np.flatnonzero(values.notna().to_numpy())
 if len(positions)<period:return result
 seed_index=positions[period-1];result.iloc[seed_index]=float(values.iloc[positions[:period]].mean())
 for i in range(seed_index+1,len(values)):
  if pd.notna(values.iloc[i]):result.iloc[i]=(result.iloc[i-1]*(period-1)+values.iloc[i])/period
  else:result.iloc[i]=result.iloc[i-1]
 return result

def indicators(f,fast=20,slow=50):
 out=f.copy();c=f.close
 for period in [10,20,50,100,200]:
  out[f'sma_{period}']=c.rolling(period,min_periods=period).mean()
  out[f'ema_{period}']=c.ewm(span=period,adjust=False,min_periods=period).mean()
 delta=c.diff();gain=wilder(delta.clip(lower=0));loss=wilder(-delta.clip(upper=0))
 out['ema_fast']=c.ewm(span=fast,adjust=False,min_periods=fast).mean();out['ema_slow']=c.ewm(span=slow,adjust=False,min_periods=slow).mean()
 rsi=100-100/(1+gain/loss.replace(0,np.nan));rsi=rsi.mask((loss==0)&(gain>0),100).mask((loss==0)&(gain==0),50);out['rsi']=rsi
 tr=pd.concat([f.high-f.low,(f.high-c.shift()).abs(),(f.low-c.shift()).abs()],axis=1).max(axis=1);out['atr']=wilder(tr)
 out['macd']=c.ewm(span=12,adjust=False,min_periods=12).mean()-c.ewm(span=26,adjust=False,min_periods=26).mean();out['macd_signal']=out.macd.ewm(span=9,adjust=False,min_periods=9).mean()
 avg=c.rolling(20).mean();std=c.rolling(20).std(ddof=0);out['bb_upper']=avg+2*std;out['bb_lower']=avg-2*std;out['resistance']=f.high.shift().rolling(20).max();out['support']=f.low.shift().rolling(20).min()
 if 'volume' in f:
  day=f.date.dt.tz_convert('Asia/Kolkata').dt.date;v=f.volume.fillna(0);typical=(f.high+f.low+c)/3
  out['vwap']=(typical*v).groupby(day).cumsum()/v.groupby(day).cumsum().replace(0,np.nan)
 return out

def backtest(f,params,start_fraction=.70):
 fast=int(params.get('fast',20));slow=int(params.get('slow',50));capital=float(params.get('capital',100000));risk=float(params.get('risk_pct',.5));cost_bps=float(params.get('cost_bps',10));slip=float(params.get('slippage_bps',5));fee=float(params.get('fee',20));stop_mult=float(params.get('stop_atr',2));target_mult=float(params.get('target_atr',3));strategy=params.get('strategy','ema');trend_period=int(params.get('trend_period',0));rsi_max=float(params.get('rsi_max',100));volume_min=float(params.get('volume_min',0))
 if not 2<=fast<slow<=250:raise ValueError('Use 2 ≤ fast EMA < slow EMA ≤ 250.')
 if not 0<capital<=1e10 or not 0<risk<=2 or not 0<stop_mult<=10 or not 0<target_mult<=20 or any(not np.isfinite(v) or v<0 for v in [cost_bps,slip,fee]):raise ValueError('Check capital, risk (0–2%), ATR limits and costs.')
 if trend_period not in [0,50,100,200] or not 30<=rsi_max<=100 or not 0<=volume_min<=10:raise ValueError('Check trend period, RSI ceiling and volume multiplier.')
 if strategy not in ['ema','breakout','rsi']:raise ValueError('Unknown strategy.')
 if len(f)<max(slow+60,trend_period+50,150):raise ValueError('Backtest needs at least 150 candles and sufficient indicator warm-up.')
 out=indicators(f,fast,slow);start=max(slow+1,int(len(f)*start_fraction));cash=capital;position=None;trades=[];curve=[];exposure=0;resolution=f.attrs.get('resolution','1D');intraday=resolution!='1D'
 if 'volume' in out:out['volume_ratio']=out.volume/out.volume.shift().rolling(20).mean().replace(0,np.nan)
 def signal(r):
  if trend_period and not r.close>r.get(f'sma_{trend_period}',np.nan):return False
  if rsi_max<100 and not r.rsi<rsi_max:return False
  if volume_min and not r.get('volume_ratio',np.nan)>=volume_min:return False
  if strategy=='ema':return bool(r.ema_fast>r.ema_slow and r.macd>r.macd_signal)
  if strategy=='breakout':return bool(r.close>r.resistance)
  return bool(r.rsi<30)
 for i in range(start,len(out)):
  row=out.iloc[i];prev=out.iloc[i-1];exited_this_bar=False
  # Signals use yesterday/previous candle's close; fills begin at this candle's open.
  if position:
   reason=None;exit_price=None
   new_day=intraday and row.date.tz_convert('Asia/Kolkata').date()!=prev.date.tz_convert('Asia/Kolkata').date()
   if new_day:reason='Missing session-close bar: exit at next available open';exit_price=row.open
   elif row.open<=position['stop']:reason='Gap through stop';exit_price=row.open
   elif row.open>=position['target']:reason='Gap through target';exit_price=row.open
   elif not signal(prev):reason='Signal exit at next open';exit_price=row.open
   elif row.low<=position['stop']:reason='Stop (stop first if both levels touched)';exit_price=position['stop']
   elif row.high>=position['target']:reason='Target';exit_price=position['target']
   if reason:
    fill=exit_price*(1-slip/10000);exit_fee=fee+fill*position['qty']*cost_bps/10000;cash+=fill*position['qty']-exit_fee
    trades.append({**position,'exit_time':row.date.isoformat(),'exit':float(fill),'exit_fee':float(exit_fee),'pnl':float((fill-position['entry'])*position['qty']-position['entry_fee']-exit_fee),'reason':reason});position=None;exited_this_bar=True
  if position is None and not exited_this_bar and signal(prev) and np.isfinite(prev.atr) and prev.atr>0:
   local=row.date.tz_convert('Asia/Kolkata');too_late=intraday and (local.hour*60+local.minute>=900 or row.date-prev.date!=pd.Timedelta(minutes=int(resolution)))
   if not too_late:
    fill=row.open*(1+slip/10000);distance=prev.atr*stop_mult
    qty=min(int(cash*risk/100/distance),int(max(0,cash-2*fee)/(fill*(1+2*cost_bps/10000))))
    if 'volume' in out and pd.notna(prev.get('volume')):qty=min(qty,int(prev.volume*.01))
    if qty>0:
     entry_fee=fee+fill*qty*cost_bps/10000;cash-=fill*qty+entry_fee
     position={'entry_time':row.date.isoformat(),'entry':float(fill),'qty':qty,'entry_fee':float(entry_fee),'stop':float(fill-distance),'target':float(fill+prev.atr*target_mult)}
     # Conservative treatment of a new position's same-bar range.
     if row.low<=position['stop'] or row.high>=position['target']:
      level=position['stop'] if row.low<=position['stop'] else position['target'];fill_out=level*(1-slip/10000);exit_fee=fee+fill_out*qty*cost_bps/10000;cash+=fill_out*qty-exit_fee
      trades.append({**position,'exit_time':row.date.isoformat(),'exit':float(fill_out),'exit_fee':float(exit_fee),'pnl':float((fill_out-position['entry'])*qty-entry_fee-exit_fee),'reason':'Same-entry-bar stop first' if row.low<=position['stop'] else 'Same-entry-bar target'});position=None
  close_session=intraday and row.date.tz_convert('Asia/Kolkata').hour*60+row.date.tz_convert('Asia/Kolkata').minute>=555+(375//int(resolution)-1)*int(resolution)
  if position and (i==len(out)-1 or close_session):
   fill=row.close*(1-slip/10000);exit_fee=fee+fill*position['qty']*cost_bps/10000;cash+=fill*position['qty']-exit_fee
   trades.append({**position,'exit_time':row.date.isoformat(),'exit':float(fill),'exit_fee':float(exit_fee),'pnl':float((fill-position['entry'])*position['qty']-position['entry_fee']-exit_fee),'reason':'Session close' if close_session else 'End of backtest'});position=None
  equity=cash+(position['qty']*row.close if position else 0);exposure+=int(position is not None);curve.append({'date':row.date.isoformat(),'equity':float(equity),'buy_hold':float(capital*row.close/out.iloc[start].open)})
 eq=np.array([capital]+[r['equity'] for r in curve]);dd=eq/np.maximum.accumulate(eq)-1;pnl=np.array([t['pnl'] for t in trades]);gains=pnl[pnl>0].sum();losses=-pnl[pnl<0].sum()
 last=out.iloc[-1];technical={k:float(last[k]) if pd.notna(last.get(k)) else None for k in ['close','ema_fast','ema_slow','rsi','atr','macd','macd_signal','bb_upper','bb_lower','support','resistance','vwap'] if k in last}
 return {'params':params,'trades':trades,'equity':curve,'net_profit':float(cash-capital),'return_pct':float((cash/capital-1)*100),'max_drawdown_pct':float(-dd.min()*100),'trade_count':len(trades),'win_rate':float((pnl>0).mean()) if len(pnl) else None,'profit_factor':float(gains/losses) if losses else None,'exposure':exposure/len(curve),'start':out.date.iloc[start].isoformat(),'end':out.date.iloc[-1].isoformat(),'technical':technical,'signal':'Long setup' if signal(last) else 'No long setup','evaluation':'Final 30% of uploaded candles; user parameters fixed for this run. Retuning after viewing results is not independent testing.','execution':'Long-only, next-open execution, 1% prior-bar volume participation cap, fees and slippage; no shorting or leverage.'}

POPULAR=[{'symbol':s,'name':n} for s,n in [('RELIANCE-EQ','Reliance Industries'),('TCS-EQ','Tata Consultancy Services'),('HDFCBANK-EQ','HDFC Bank'),('INFY-EQ','Infosys'),('ICICIBANK-EQ','ICICI Bank'),('SBIN-EQ','State Bank of India'),('ITC-EQ','ITC'),('LT-EQ','Larsen & Toubro')]]
_SEARCH_CACHE={}
_MASTER_CACHE=None
MASTER_URL='https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv'
def equity_master():
 global _MASTER_CACHE
 if _MASTER_CACHE and time.time()-_MASTER_CACHE[0]<86400:return _MASTER_CACHE[1]
 import io
 r=requests.get(MASTER_URL,timeout=15);r.raise_for_status();f=pd.read_csv(io.StringIO(r.text));f.columns=f.columns.str.strip()
 if not {'SYMBOL','NAME OF COMPANY','SERIES'}.issubset(f):raise ValueError('Official equity-list format changed.')
 rows=[{'symbol':str(x['SYMBOL'])+'-EQ','name':str(x['NAME OF COMPANY']),'type':'Equity'} for x in f.to_dict('records') if str(x['SERIES']).strip()=='EQ'];_MASTER_CACHE=(time.time(),rows);return rows

def search(query):
 q=query.strip().upper().removeprefix('NSE:');plain=q.removesuffix('-EQ')
 if not 2<=len(q)<=60:raise ValueError('Enter 2–60 characters of an NSE symbol or company name.')
 cached=_SEARCH_CACHE.get(q)
 if cached and time.time()-cached[0]<300:return cached[1]
 found=[];warnings=[];source=MASTER_URL
 try:
  master=equity_master();tokens=plain.split()
  found=[r for r in master if all(t in (r['symbol']+' '+r['name']).upper() for t in tokens)]
 except (requests.RequestException,ValueError,TypeError):warnings.append('Equity directory unavailable; using charting search where possible.')
 if not found:
  try:
   r=requests.get(BASE+'/exchanges/symbolsDynamic',params={'symbol':q,'segment':''},timeout=15);r.raise_for_status();payload=r.json()
   if not payload.get('status'):raise ValueError('Official symbol search is unavailable.')
   for x in payload.get('data',[]):
    if x.get('type')=='Index' or (x.get('type')=='Equity' and str(x.get('symbol','')).endswith('-EQ')):found.append({'symbol':x['symbol'],'name':x.get('description',x['symbol']),'type':x['type']})
   source=SOURCE
  except (requests.RequestException,TypeError,ValueError):
   if warnings:raise SourceError('Both NSE directories are unavailable. Retry later or import an official CSV.',503) from None
   warnings.append('Charting fallback unavailable. No matching EQ equity in the current official directory.')
 found.sort(key=lambda x:(x['symbol'].removesuffix('-EQ')!=plain,not x['symbol'].startswith(plain),x['symbol']))
 result={'query':query,'results':found[:25],'source':source,'warnings':warnings,'retrieved_at':pd.Timestamp.now(tz='UTC').isoformat()};_SEARCH_CACHE[q]=(time.time(),result);return result

def optimize(f,params):
 if len(f)<600:raise ValueError('Strategy selection needs at least 600 candles. More independent sessions are preferable.')
 # The first 70% is the only data used to select parameters. The final 30% is scored once.
 development=f.iloc[:int(len(f)*.70)].copy();development.attrs=f.attrs.copy();candidates=[]
 for fast,slow in [(10,50),(20,50),(20,100),(50,200)]:
  for stop,target in [(1.5,3),(2,3),(2.5,4)]:
   config={**params,'fast':fast,'slow':slow,'stop_atr':stop,'target_atr':target}
   try:r=backtest(development,config,start_fraction=.55)
   except ValueError:continue
   score=r['return_pct']-r['max_drawdown_pct']*.5 if r['trade_count']>=3 else -1e12
   candidates.append({'params':config,'development_return_pct':r['return_pct'],'development_drawdown_pct':r['max_drawdown_pct'],'trades':r['trade_count'],'score':score})
 eligible=[r for r in candidates if r['score']>-1e11]
 if not eligible:raise ValueError('No configuration produced three completed development trades. Keep manual settings or collect more history.')
 winner=max(eligible,key=lambda r:r['score']);final=backtest(f,winner['params']);final['selection']={'candidate_count':len(candidates),'selected_on':'First 70% only; selection simulation uses its last 45%','criterion':'Development return minus half maximum drawdown; at least 3 trades','development_end':development.date.iloc[-1].isoformat(),'candidates':candidates,'selected_params':winner['params'],'limitation':'Repeatedly re-running after inspecting the final test is not independent validation.'};return final
