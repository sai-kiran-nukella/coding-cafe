"""Read-only, explicit migration from the previous single-user Streamlit SQLite store."""
import argparse,json,sqlite3
from pathlib import Path
import pandas as pd
from backend import data,store

def migrate(path):
 source=Path(path).resolve()
 if not source.is_file():raise ValueError('Legacy database not found.')
 report={'histories':0,'sales':0,'skipped':[]}
 with sqlite3.connect(source.as_uri()+'?mode=ro',uri=True) as c:
  tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  if 'observations' in tables:
   records=[json.loads(r[0]) for r in c.execute('SELECT payload FROM observations')]
   if records:
    frame=pd.DataFrame(records)
    keys=['city','product','market','variety','grade','basis','unit','source']
    for key,g in frame.groupby(keys,dropna=False):
     m=dict(zip(keys,key));m['kind']='seller';m['synthetic']='synthetic' in str(m['source']).lower()
     try:
      raw=g.to_csv(index=False).encode();f,q=data.parse(raw,'seller',m);m.update(q);m['quality']=data.quality(f,'seller');m['source_verified']=False;m['retrieved_at']=pd.Timestamp.now(tz='UTC').isoformat()
      import base64
      m['raw_base64']=base64.b64encode(raw).decode();store.dataset(m,f,raw);report['histories']+=1
     except Exception as e:report['skipped'].append({'history':str(key),'reason':str(e)})
  if 'sales' in tables:
   for payload, in c.execute('SELECT payload FROM sales'):
    s=json.loads(payload)
    try:
     if s.get('base_unit')!='kg':raise ValueError('Non-weight legacy sale retained only in the original database; this edition uses weight-based seller decisions.')
     result={'quantity_kg':s['quantity_base'],'saleable_kg':s['saleable'],'revenue':s['revenue'],'purchase_cost':s['purchase'],'selling_cost':s['expenses'],'profit':s['profit'],'break_even':s['break_even']}
     store.save('sales',{'buyer':s['buyer'],'stock':s['product'],'city':s['city'],'date':s['date'],'note':s.get('note','')+' [Legacy totals; original cost allocation unavailable]','inputs':{'legacy':True},'result':result},id='legacy-'+s['id']);report['sales']+=1
    except Exception as e:report['skipped'].append({'sale':s.get('id'),'reason':str(e)})
 return report
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('database');args=p.parse_args();print(json.dumps(migrate(args.database),indent=2))
