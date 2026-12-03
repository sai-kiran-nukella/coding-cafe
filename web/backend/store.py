import os,json,sqlite3,uuid,hashlib
from pathlib import Path
import pandas as pd

def db():
 p=Path(os.environ.get('PRICEWISE_DB',str(Path(__file__).resolve().parents[1]/'data'/'pricewise.sqlite3')));p.parent.mkdir(parents=True,exist_ok=True)
 c=sqlite3.connect(p,timeout=30);c.row_factory=sqlite3.Row;c.execute('PRAGMA journal_mode=WAL')
 for name in ['datasets','runs','sales','paper']:
  c.execute(f'CREATE TABLE IF NOT EXISTS pw_{name}(id TEXT PRIMARY KEY,payload TEXT NOT NULL,created TEXT NOT NULL)')
 return c

def save(kind,payload,id=None,connection=None):
 id=id or str(uuid.uuid4());payload={**payload,'id':id}
 values=(id,json.dumps(payload,allow_nan=False),pd.Timestamp.now(tz='UTC').isoformat())
 if connection is not None:connection.execute(f'INSERT OR REPLACE INTO pw_{kind} VALUES(?,?,?)',values)
 else:
  with db() as c:c.execute(f'INSERT OR REPLACE INTO pw_{kind} VALUES(?,?,?)',values)
 return payload

def all_rows(kind):
 with db() as c:return [json.loads(r['payload']) for r in c.execute(f'SELECT * FROM pw_{kind} ORDER BY created DESC')]
def get(kind,id):
 with db() as c:r=c.execute(f'SELECT payload FROM pw_{kind} WHERE id=?',(id,)).fetchone()
 if r is None:raise ValueError('Saved record not found.')
 return json.loads(r[0])
def dataset(meta,frame,raw):
 stable={k:v for k,v in meta.items() if k in ['kind','city','product','market','variety','grade','basis','unit','symbol','resolution','adjustment','instrument_type','source','synthetic','clock_convention']}
 records=json.loads(frame.to_json(orient='records',date_format='iso'))
 digest=hashlib.sha256((json.dumps(stable,sort_keys=True)+json.dumps(records,sort_keys=True)).encode()).hexdigest()
 for d in all_rows('datasets'):
  if d.get('fingerprint')==digest:
   return save('datasets',{**d,**meta,'fingerprint':digest,'rows':records,'count':len(frame)},id=d['id'])
 return save('datasets',{**meta,'fingerprint':digest,'rows':records,'count':len(frame)})

def frame(d):
 f=pd.DataFrame(d['rows']);f['date']=pd.to_datetime(f.date,utc=True);return f.sort_values('date').reset_index(drop=True)
