"""Chronological selection, prequential refits, fixed calibration, untouched final scoring."""
import math
import numpy as np
import pandas as pd
from .nn import Net
VERSION='6.1-causal-strategy-returns'

def mean(a):return float(np.mean(a))
def strategy_features(frame, tech, horizon):
 """All features are known after the origin candle closes.

 A signal at s enters at open[s+1]. Its h-bar gross return becomes
 observable at close[s+h]. The context covers the last 60 completed bars.
 """
 signals = {
  'trend': (tech.ema_10 > tech.ema_50) & (tech.macd > tech.macd_signal),
  'pullback': (tech.rsi < 30) & (frame.close > tech.sma_50),
 }
 if 'volume' in frame:
  previous_volume = frame.volume.shift().rolling(20).mean()
  signals['breakout'] = (frame.close > tech.resistance) & (frame.volume >= 1.2 * previous_volume) & (previous_volume > 0)
 gross_return = np.log(frame.close / frame.open.shift(horizon - 1))
 result = {}
 for name, signal in signals.items():
  completed = signal.astype(float).shift(horizon)
  count = completed.rolling(60, min_periods=1).sum()
  total = (completed * gross_return).rolling(60, min_periods=1).sum()
  result[f'{name}_signal'] = signal.astype(float)
  result[f'{name}_completed_signals'] = count
  result[f'{name}_prior_return'] = total / count.where(count >= 3)
 return result

def matrix(f,horizon=1):
 p=np.log(f.price.astype(float));r=p.diff();cols={}
 for lag in [1,3,7,10,20,50]:cols[f'change_{lag}']=p-p.shift(lag)
 for period in [7,10,20,50,100,200]:
  avg=p.rolling(period,min_periods=period).mean();cols[f'gap_ma{period}']=p-avg;cols[f'ma{period}_available']=avg.notna().astype(float)
 for period in [7,20,50]:cols[f'volatility_{period}']=r.rolling(period).std(ddof=0)
 dates=f.date.dt.tz_convert('Asia/Kolkata');doy=dates.dt.dayofyear;dow=dates.dt.dayofweek
 cols.update(year_sin=np.sin(2*np.pi*doy/365.25),year_cos=np.cos(2*np.pi*doy/365.25),weekday_sin=np.sin(2*np.pi*dow/7),weekday_cos=np.cos(2*np.pi*dow/7))
 if {'open','high','low','close'}.issubset(f):
  from .nse import indicators
  technical=indicators(f)
  cols.update(strategy_features(f,technical,horizon))
  for key in ['rsi','atr','macd','macd_signal','bb_upper','bb_lower']:
   cols[key]=technical[key]/(100 if key=='rsi' else f.price)
  cols['candle_body']=(f.close-f.open)/f.price;cols['candle_range']=(f.high-f.low)/f.price;cols['opening_gap']=(f.open-f.close.shift())/f.close.shift()
  for period in [10,20,50,100,200]:cols[f'gap_ema{period}']=(f.price-technical[f'ema_{period}'])/f.price
 for c in ['arrivals','rainfall','temperature','fuel','demandindex','volume']:
  if c in f:
   v=pd.to_numeric(f[c],errors='coerce').replace([np.inf,-np.inf],np.nan).ffill(limit=7);cols[c]=v;cols[c+'_available']=v.notna().astype(float)
   if c in ['volume','arrivals']:cols[c+'_relative20']=v/v.rolling(20).mean().replace(0,np.nan)-1
 out=pd.DataFrame(cols).replace([np.inf,-np.inf],np.nan).fillna(0)
 return out.to_numpy(float),list(out.columns)

def pairs(f,kind,h):
 if kind=='seller':
  ds=f.date.dt.tz_convert('Asia/Kolkata').dt.strftime('%Y-%m-%d');lookup={v:i for i,v in enumerate(ds)}
  targets=[lookup.get((pd.Timestamp(v)+pd.Timedelta(days=h)).strftime('%Y-%m-%d'),-1) for v in ds]
 else:targets=[t+h if t+h<len(f) else -1 for t in range(len(f))]
 return np.array([t for t,j in enumerate(targets) if t>=21 and j>t]),np.array(targets)

def analyze(f,kind,horizon=1,synthetic=False,now=None,epochs=65):
 original_n=len(f)
 if original_n>5000:f=f.tail(5000).reset_index(drop=True)
 n=len(f);h=int(horizon)
 if n<240:raise ValueError('A defensible four-part test needs at least 240 observations. Two to three years of seller history is preferable.')
 if not 1<=h<=(14 if kind=='seller' else 20):raise ValueError('Choose a supported forecast horizon.')
 if not np.isfinite(f.price).all() or (f.price<=0).any():raise ValueError('Invalid prices.')
 X,names=matrix(f,h);y=np.log(f.price.to_numpy(float));orig,target=pairs(f,kind,h)
 t1,t2,t3=int(n*.55),int(n*.70),int(n*.85)
 tr=orig[target[orig]<t1];va=orig[(orig>=t1)&(target[orig]<t2)];cal=orig[(orig>=t2)&(target[orig]<t3)];te=orig[(orig>=t3)&(target[orig]<n)]
 if min(map(len,[tr,va,cal,te]))<12:raise ValueError('Too few exact-horizon targets in one split. Use a shorter horizon or a longer, more complete history.')
 methods=['Last price','7-observation average','Ridge regression','NumPy network','Boosted trees','Extra trees'];curves=[]
 def fit(method,indices,validation=None,fixed_epochs=None):
  indices=indices[-1200:];mu=X[indices].mean(0);sd=X[indices].std(0)+1e-8
  active=sd>1e-7
  scale=lambda v:np.clip((X[v]-mu)/sd,-8,8)*active
  change=y[target[indices]]-y[indices];ys=max(float(np.std(change)),.003)
  if method=='Ridge regression':
   A=np.c_[np.ones(len(indices)),scale(indices)];penalty=np.eye(A.shape[1]);penalty[0,0]=.001
   w=np.linalg.solve(A.T@A+2*penalty,A.T@(change/ys))
   return lambda rows:np.exp(y[rows]+np.clip(np.c_[np.ones(len(rows)),scale(rows)]@w*ys,-.5,.5)),None
  if method in ['Boosted trees','Extra trees']:
   if method=='Boosted trees':
    from sklearn.ensemble import HistGradientBoostingRegressor
    model=HistGradientBoostingRegressor(max_iter=90,max_leaf_nodes=7,l2_regularization=8,learning_rate=.04,min_samples_leaf=20,early_stopping=False,random_state=41)
   else:
    from sklearn.ensemble import ExtraTreesRegressor
    model=ExtraTreesRegressor(n_estimators=64,max_depth=5,min_samples_leaf=12,max_features=.8,n_jobs=1,random_state=41)
   model.fit(scale(indices),change/ys)
   return lambda rows:np.exp(y[rows]+np.clip(model.predict(scale(rows))*ys,-.5,.5)),None
  net=Net((len(names),16,8,1),seed=41,l2=.001);net.W[-1].fill(0.0)
  train_x=scale(indices);train_y=change/ys
  rng=np.random.default_rng(41);best=math.inf;snap=None;best_epoch=1;stale=0
  for epoch in range(fixed_epochs or epochs):
   loss=net.epoch(train_x,train_y,.004,batch=64,rng=rng,delta=1.5)
   if validation is not None:
    train_actual=np.exp(y[target[indices]])
    train_pred=np.exp(y[indices]+np.clip(net.forward(train_x).ravel()*ys,-.5,.5))
    train_error=np.abs(train_pred-train_actual)
    val_actual=np.exp(y[target[validation]])
    pred=np.exp(y[validation]+np.clip(net.forward(scale(validation)).ravel()*ys,-.5,.5))
    val_error=np.abs(pred-val_actual);val_mae=mean(val_error)
    curves.append({'epoch':epoch+1,'training_mae':mean(train_error),'validation_mae':val_mae,
                   'training_error_pct':100*mean(train_error/train_actual),
                   'validation_error_pct':100*mean(val_error/val_actual),'normalized_loss':loss})
    if val_mae<best-1e-8:best=val_mae;best_epoch=epoch+1;snap=([v.copy() for v in net.W],[v.copy() for v in net.b]);stale=0
    else:stale+=1
    if stale>=12:break
  if snap:net.W,net.b=snap
  weight=scale_nn
  return lambda rows:np.exp(y[rows]+weight*np.clip(net.forward(scale(rows)).ravel()*ys,-.5,.5)),best_epoch
 def baseline(method,rows):
  return np.exp(y[rows]) if method=='Last price' else np.array([np.exp(y[t-6:t+1]).mean() for t in rows])
 initial={};best_epoch=None;scale_nn=1.0
 for method in methods[2:]:
  if method=='NumPy network':
   # Tune epochs and how much to trust the network using a purged inner window.
   split=tr[int(.8*len(tr))]; inner_train=tr[target[tr]<split]; inner_val=tr[tr>=split]
   tuned,epoch=fit(method,inner_train,inner_val)
   change=np.log(tuned(inner_val))-y[inner_val]
   scale_nn=min((.25,.5,1.),key=lambda weight:mean(np.abs(np.exp(y[inner_val]+weight*change)-np.exp(y[target[inner_val]]))))
   initial[method],_=fit(method,tr,fixed_epochs=epoch)
  else:
   initial[method],epoch=fit(method,tr)
  if epoch:best_epoch=epoch
 def val_prediction(method):return baseline(method,va) if method in methods[:2] else initial[method](va)
 validation={m:mean(np.abs(np.exp(y[target[va]])-val_prediction(m))) for m in methods}
 chosen=min(validation,key=validation.get)
 # The candidate is fixed now. Refit only on labels that have arrived by each prediction origin.
 def rolling(rows,method):
  if method in methods[:2]:return baseline(method,rows)
  values=[];predictor=None
  for j,t in enumerate(rows):
   if predictor is None or j%20==0:
    available=orig[target[orig]<=t];predictor,_=fit(method,available,fixed_epochs=best_epoch if method=='NumPy network' else None)
   values.append(float(predictor(np.array([t]))[0]))
  return np.array(values)
 cp=rolling(cal,chosen);res=np.abs(np.log(np.exp(y[target[cal]])/cp));rank=min(len(res)-1,int(np.ceil((len(res)+1)*.9))-1);q=float(np.sort(res)[rank])
 all_test={m:rolling(te,m) for m in methods};actual=np.exp(y[target[te]]);pred=all_test[chosen];base=all_test['Last price'];errors={m:mean(np.abs(actual-p)) for m,p in all_test.items()};skill=1-errors[chosen]/errors['Last price'] if errors['Last price']>0 else 0
 denominator=mean(np.abs(np.diff(np.exp(y[:t1]))));mase=errors[chosen]/denominator if denominator else None
 ledger=[{'origin':f.date.iloc[t].isoformat(),'date':f.date.iloc[target[t]].isoformat(),'actual':float(actual[i]),'predicted':float(pred[i]),'baseline':float(base[i]),'low':float(pred[i]*np.exp(-q)),'high':float(pred[i]*np.exp(q))} for i,t in enumerate(te)]
 # Live prediction uses only fully realized labels, never a future target.
 last=n-1
 if chosen in methods[:2]:point=float(baseline(chosen,np.array([last]))[0])
 else:
  live,_=fit(chosen,orig[target[orig]<=last],fixed_epochs=best_epoch if chosen=='NumPy network' else None);point=float(live(np.array([last]))[0])
 now=pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz='UTC');now=now.tz_localize('UTC') if now.tzinfo is None else now
 age=(now-f.date.iloc[-1]).total_seconds();fresh=age<=(7*86400 if kind=='seller' else (7*86400 if f.attrs.get('resolution','1D')=='1D' else int(f.attrs['resolution'])*60*3))
 has_skill=chosen!='Last price' and skill>=.05
 target_supported=True;target_date=None
 if kind=='seller':
  local=f.date.dt.tz_convert('Asia/Kolkata');counts=local.tail(90).dt.dayofweek.value_counts();target_date=(local.iloc[-1]+pd.Timedelta(days=h)).strftime('%Y-%m-%d');target_supported=int(counts.get(pd.Timestamp(target_date).dayofweek,0))>=3
 reasons=[]
 if not has_skill:reasons.append('Selected method has not cleared a 5% final-test improvement over last price.')
 if not fresh:reasons.append('The latest observation is too old for a current outlook.')
 if not target_supported:reasons.append('No recent reporting evidence for the target weekday; confirm market availability before using a model price.')
 if synthetic:reasons.append('Synthetic/test data: learning only, not a market forecast.')
 splits={name:{'count':len(rows),'start':f.date.iloc[rows[0]].isoformat(),'end':f.date.iloc[target[rows[-1]]].isoformat()} for name,rows in [('train',tr),('validation',va),('calibration',cal),('test',te)]}
 last_price=float(f.price.iloc[-1])
 change=round(point,2)-round(last_price,2)
 directions=np.sign(np.round(pred,2)-np.round(base,2))
 observed=np.sign(np.round(actual,2)-np.round(base,2))
 calls=int(np.count_nonzero(directions))
 hits=int(np.sum((directions!=0)&(directions==observed)))
 return {'test_count':len(te),'test_mape_pct':100*mean(np.abs(actual-pred)/actual),
         'baseline_mape_pct':100*mean(np.abs(actual-base)/actual),
         'direction_summary':{'calls':calls,'hits':hits,'accuracy':hits/calls if calls else None},
         'model_version':VERSION,'horizon':h,'horizon_unit':'calendar days' if kind=='seller' else 'bars','selected':chosen,'validation_errors':validation,'errors':errors,'skill':float(skill),'mase':mase,'coverage':mean((actual>=pred*np.exp(-q))&(actual<=pred*np.exp(q))),'band_label':'90% calibrated historical-error band; future coverage not guaranteed','forecast':{'price':point,'last_price':last_price,'change':change,'change_pct':100*change/last_price,'direction':'up' if change>0 else 'down' if change<0 else 'flat','low':point*np.exp(-q),'high':point*np.exp(q),'target_date':target_date,'target_weekday_supported':target_supported},'actionable':has_skill and fresh and not synthetic and target_supported,'reasons':reasons,'test':ledger,'curves':curves,'best_epoch':best_epoch,'network_return_weight':scale_nn,'features':names,'splits':splits,'refit_every':20,'sample_count':n,'original_sample_count':original_n,'direction_accuracy':mean(np.sign(pred-base)==np.sign(actual-base)),'origin':f.date.iloc[-1].isoformat(),'interpretation':'Conditional price forecast, not an identified supply-demand equilibrium.'}
