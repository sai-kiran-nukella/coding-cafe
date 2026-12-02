import math
from . import units

def proceeds(quantity,unit,cost,price,transport=0,fee=0,other=0,lost=0,days=0,storage=0):
 unit=units.canonical(unit);base_unit=units.base(unit)
 vals=[quantity,cost,price,transport,fee,other,lost,days,storage]
 if any(not math.isfinite(v) or v<0 for v in vals) or quantity<=0:raise ValueError('Use finite, non-negative amounts and a positive quantity.')
 kg=quantity*units.factor(unit)
 if lost>kg:raise ValueError('Stock lost cannot exceed starting quantity.')
 sold=kg-lost;revenue=sold*price;expenses=transport+fee+other+days*storage;purchase=kg*cost
 result={'quantity_base':kg,'saleable':sold,'base_unit':base_unit,'revenue':revenue,'purchase_cost':purchase,'selling_cost':expenses,'profit':revenue-purchase-expenses,'break_even':(purchase+expenses)/sold if sold else None}
 if any(not math.isfinite(v) for v in result.values() if isinstance(v,(int,float))):raise ValueError('Amounts are too large.')
 if base_unit=='kg':result.update({'quantity_kg':kg,'saleable_kg':sold})
 return result

def comparison(p,run=None):
 now=proceeds(p['quantity'],p['unit'],p['cost'],p['price'],p['transport'],p['fee'],p['other'],p['lost'])
 wait_price=p.get('future_price');origin='Your entered scenario';band=None
 if p.get('use_model'):
  if not run or not run.get('actionable'):raise ValueError('No usable model forecast. Run an eligible, recent history with demonstrated skill, or enter an absolute scenario price.')
  if int(run['horizon'])!=int(p['days']):raise ValueError('Forecast horizon must equal the waiting period.')
  wait_price=run['forecast']['price'];origin='Model forecast';band=run['forecast']
 if wait_price is None:raise ValueError('Enter a future price per base unit, or use an eligible forecast.')
 if p['future_lost']<p['lost']:raise ValueError('Total loss after waiting cannot be smaller than loss already incurred.')
 wait=proceeds(p['quantity'],p['unit'],p['cost'],wait_price,p['transport'],p['fee'],p['other'],p['future_lost'],p['days'],p['storage'])
 eligible=p['days']<=p['shelf'] and not(p.get('cash_today') and p['days']>0)
 result={'now':now,'wait':wait,'difference':wait['profit']-now['profit'],'waiting_eligible':eligible,'price_origin':origin,'future_price':wait_price}
 if band:
  result['waiting_profit_range']=[proceeds(p['quantity'],p['unit'],p['cost'],price,p['transport'],p['fee'],p['other'],p['future_lost'],p['days'],p['storage'])['profit'] for price in [band['low'],band['high']]]
 return result
