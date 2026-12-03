"""Price-history facts + local learning from explicitly recorded storage outcomes."""
import numpy as np
import pandas as pd
from . import units

def suggest(d,f,sales):
 base=d.get('base_unit',units.base(d.get('unit','kg')));recent=f.tail(90);gaps=f.date.diff().dt.total_seconds().dropna()/86400
 history=[s for s in sales if s.get('stock','').casefold()==d['product'].casefold() and s.get('city')==d['city'] and bool(s.get('synthetic',False))==bool(d.get('synthetic',False)) and not s.get('inputs',{}).get('legacy') and units.base(s.get('inputs',{}).get('unit','kg'))==base]
 previous=history[0]['inputs'] if history else {};unit=previous.get('unit',d.get('unit',base))
 # Costs can be remembered, but are never identified from market-price variation.
 values={'price':float(f.price.iloc[-1]),'unit':unit,'quantity':previous.get('quantity',(100 if base!='piece' else 12)/units.factor(unit)),'cost':previous.get('cost'),'transport':previous.get('transport',0),'fee':previous.get('fee',0),'other':previous.get('other',0),'lost':0,'future_price':float(f.price.iloc[-1]),'future_lost':None,'storage':None,'shelf':None,'days':max(1,min(14,int(round(float(gaps.median()))))) if len(gaps) else 1}
 provenance={'price':'Latest observed source quote; confirm your buyer’s offer','future_price':'No-change scenario, not a model forecast','quantity':'Your last same-product/city sale' if previous else 'Editable starter quantity','cost':'Your last same-product/city sale' if previous else 'Your actual cost is required','unit':d.get('unit_source','Saved source unit'),'days':'Median reporting cadence; not a recommendation to wait','storage':'Unknown: enter your actual cost','future_lost':'Unknown: enter an expected absolute loss','shelf':'Unknown: confirm your stock’s remaining saleable days'}
 counts=f.date.tail(90).dt.tz_convert('Asia/Kolkata').dt.dayofweek.value_counts()
 cadence=max(1,min(14,int(round(float(gaps.median()))))) if len(gaps) else 1
 expected=set(counts[counts>=3].index)
 next_report=next((h for h in range(cadence,15) if (f.date.iloc[-1].tz_convert('Asia/Kolkata')+pd.Timedelta(days=h)).dayofweek in expected),cadence)
 values['days']=next_report;provenance['days']='Next usual reporting weekday, using recent history and cadence; not a recommendation to wait'
 observations=[]
 for s in sorted(history,key=lambda x:x.get('date','')):
  o=s.get('storage_observation')
  if not o:continue
  qty=s['inputs']['quantity']*units.factor(s['inputs']['unit']);days=o['days'];observations.append((qty,days,o['cost_total']/days,o['lost']/qty))
 learning={'records':len(observations),'method':'Not enough confirmed storage outcomes','trained':False,'validation_mae':None}
 if len(observations)>=3:
  a=np.array(observations);days=max(1,min(14,int(round(np.median(a[:,1])))));qty=values['quantity']*units.factor(unit)
  values.update(days=days,storage=float(np.median(a[:,2])),future_lost=float(min(qty,np.median(a[:,3])*qty)))
  provenance.update(days='Median actual storage duration in your recorded sales',storage='Median confirmed cost/day in your recorded sales',future_lost='Median confirmed loss fraction scaled to this quantity')
  learning['method']='Median confirmed storage outcomes'
  if len(a)>=20:
   from sklearn.linear_model import Ridge
   cut=int(len(a)*.75);X=np.c_[np.log1p(a[:,0]),a[:,1]];targets=np.c_[np.log1p(a[:,2]),a[:,3]];mu=X[:cut].mean(0);sd=X[:cut].std(0)+1e-8
   model=Ridge(alpha=5).fit((X[:cut]-mu)/sd,targets[:cut]);pred=model.predict((X[cut:]-mu)/sd);baseline=np.broadcast_to(np.median(targets[:cut],axis=0),pred.shape)
   # Require improvement in both targets before using a learned estimate.
   err=np.abs(pred-targets[cut:]).mean(0);base_err=np.abs(baseline-targets[cut:]).mean(0)
   learning.update(validation_mae={'log_storage_cost':float(err[0]),'loss_fraction':float(err[1])},holdout_records=len(a)-cut)
   if np.all(err<base_err*.95):
    model.fit((X-mu)/sd,targets);v=model.predict((np.array([[np.log1p(qty),days]])-mu)/sd)[0];values['storage']=float(np.expm1(np.clip(v[0],0,np.log1p(max(a[:,2].max()*2,1)))));values['future_lost']=float(np.clip(v[1],0,1)*qty)
    learning.update(method='Ridge model trained on confirmed storage outcomes',trained=True);provenance.update(storage='Learned from your confirmed storage costs; review',future_lost='Learned from your confirmed stock losses; review')
 stats={'observations':len(f),'cadence_days':round(float(gaps.median()),1) if len(gaps) else None,'recent_median':float(recent.price.median()),'recent_low':float(recent.price.quantile(.1)),'recent_high':float(recent.price.quantile(.9)),'daily_log_volatility':float(np.log(recent.price).diff().std()) if len(recent)>1 else None,'base_unit':base}
 return {**values,'provenance':provenance,'learning':learning,'history_stats':stats,'base_unit':base,'unit_options':units.options(base)}
