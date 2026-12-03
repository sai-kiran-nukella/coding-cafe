import io,json,os,tempfile,unittest
from unittest.mock import patch,Mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np,pandas as pd
from fastapi.testclient import TestClient
from backend.app import app
from backend import store,data,forecast,nse,economics

def frame(n=520,kind='seller'):
 dates=pd.bdate_range('2023-01-02',periods=n,tz='Asia/Kolkata').tz_convert('UTC');rng=np.random.default_rng(2)
 p=30+4*np.sin(np.arange(n)/24)+np.cumsum(rng.normal(0,.15,n));f=pd.DataFrame({'date':dates,'price':p})
 if kind=='nse':f=f.assign(open=p-.1,high=p+.6,low=p-.6,close=p,volume=100000.)
 return f

class Core(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.patch=patch.dict(os.environ,{'PRICEWISE_DB':str(Path(self.tmp.name)/'db.sqlite')});self.patch.start();self.client=TestClient(app)
 def tearDown(self):self.patch.stop();self.tmp.cleanup()
 def seed(self,kind='seller'):
  f=frame(kind=kind);m={'kind':kind,'source':'Synthetic test fixture','synthetic':True,'city':'Hyderabad','product':'Tomato','market':'Test','variety':'Local','grade':'A','basis':'wholesale','symbol':'TCS-EQ','instrument_type':'Equity','resolution':'1D','retrieved_at':'2026-01-01T00:00:00Z','quality':data.quality(f,kind),'raw_base64':''}
  return store.dataset(m,f,b'fixture')
 def test_absolute_proceeds_and_unit_equivalence(self):
  a=economics.proceeds(500,'kg',10,15,300,100,20,50,3,50)
  b=economics.proceeds(5,'quintal',10,15,300,100,20,50,3,50)
  self.assertEqual(a,b);self.assertEqual(a['profit'],1180);self.assertEqual(a['purchase_cost'],5000)
  self.assertIsNone(economics.proceeds(100,'kg',10,15,lost=100)['break_even'])
  with self.assertRaises(ValueError):economics.proceeds(10,'kg',1,2,lost=11)
 def test_comparison_binds_horizon_and_deadline(self):
  p={'quantity':100,'unit':'kg','cost':10,'price':15,'transport':0,'fee':0,'other':0,'lost':0,'future_price':16,'future_lost':10,'days':3,'storage':0,'shelf':2}
  r=economics.comparison(p);self.assertFalse(r['waiting_eligible']);self.assertEqual(r['difference'],-60)
  with self.assertRaises(ValueError):economics.comparison({**p,'use_model':True},{'actionable':True,'horizon':7})
 def test_seller_does_not_accept_tcs_or_mixed_cities(self):
  meta={'city':'Hyderabad','product':'TCS-EQ','market':'Test','source':'Test','unit':'kg'}
  with self.assertRaisesRegex(ValueError,'Securities'):data.parse(b'date,price\n2025-01-01,3000\n','seller',meta)
  meta['product']='Tomato'
  with self.assertRaises(ValueError):data.parse(b'date,price,city\n2025-01-01,30,Mumbai\n','seller',meta)
  with self.assertRaisesRegex(ValueError,'securities'):data.parse(b'date,open,high,low,close\n2025-01-01,1,2,1,2\n','seller',meta)
 def test_import_units_missing_optional_fields_and_duplicates(self):
  m={'city':'Hyderabad','product':'Tomato','market':'Test','source':'Test','unit':'quintal'}
  f,q=data.parse(b'date,price\n2025-01-01,1500\n2025-01-02,1600','seller',m);self.assertEqual(f.price.iloc[0],15);self.assertEqual(q['accepted_rows'],2)
  with self.assertRaisesRegex(ValueError,'Duplicate'):data.parse(b'date,price\n2025-01-01,1500\n2025-01-01,1600','seller',m)
 def test_ohlc_validation_and_intraday_alignment(self):
  m={'symbol':'TCS-EQ','source':'Test','resolution':'5','adjustment':'raw'}
  with self.assertRaises(ValueError):data.parse(b'date,open,high,low,close\n2025-01-02 09:16:00,10,11,9,10','nse',m)
  with self.assertRaises(ValueError):data.parse(b'date,open,high,low,close\n2025-01-02 09:15:00,10,9,8,10','nse',m)
  f,_=data.parse(b'date,open,high,low,close\n2025-01-02 09:20:00,10,11,9,10\n2025-01-02 09:15:00,10,11,9,10','nse',m);self.assertTrue(f.date.is_monotonic_increasing)
 def test_calendar_target_is_exact_and_horizon_labels_are_purged(self):
  f=frame();orig,target=forecast.pairs(f,'seller',3)
  for t in orig[:100]:self.assertEqual((f.date.iloc[target[t]]-f.date.iloc[t]).days,3)
  result=forecast.analyze(f,'seller',3,synthetic=True,epochs=12)
  self.assertLess(result['splits']['train']['end'],result['splits']['validation']['start'])
  self.assertLess(result['splits']['validation']['end'],result['splits']['calibration']['start'])
  self.assertLess(result['splits']['calibration']['end'],result['splits']['test']['start']);self.assertFalse(result['actionable'])
 def test_test_future_cannot_change_selection_calibration_or_first_forecast(self):
  f=frame(n=360);a=forecast.analyze(f,'nse',1,synthetic=True,epochs=12)
  changed=f.copy();changed.loc[330:,'price']*=1.4;b=forecast.analyze(changed,'nse',1,synthetic=True,epochs=12)
  self.assertEqual(a['selected'],b['selected']);self.assertEqual(a['validation_errors'],b['validation_errors']);self.assertEqual(a['test'][0],b['test'][0]);self.assertNotEqual(a['errors'],b['errors'])
 def test_indicators_are_causal_and_rsi_flat_is_fifty(self):
  f=frame(kind='nse');a=nse.indicators(f);b=f.copy();b.loc[300:,'close']*=1.5;b=nse.indicators(b)
  pd.testing.assert_frame_equal(a.iloc[:300],b.iloc[:300]);flat=f.copy();flat[['open','close','price']]=30;flat['high']=31;flat['low']=29
  self.assertEqual(nse.indicators(flat).rsi.iloc[-1],50)
 def test_strategy_charges_reduce_returns_and_execution_timestamps_are_real(self):
  f=frame(kind='nse');a=nse.backtest(f,{'fee':0,'cost_bps':0,'slippage_bps':0});b=nse.backtest(f,{'fee':20,'cost_bps':10,'slippage_bps':5})
  self.assertGreater(a['trade_count'],0);self.assertGreaterEqual(a['net_profit'],b['net_profit'])
  for t in b['trades']:self.assertGreaterEqual(pd.Timestamp(t['exit_time']),pd.Timestamp(t['entry_time']));self.assertGreater(t['qty'],0)
 def test_dataset_idempotence_and_restart_persistence(self):
  d=self.seed();m={k:v for k,v in d.items() if k not in ['id','fingerprint','rows','count']};m['retrieved_at']='2026-01-02T00:00:00Z';again=store.dataset(m,frame(),b'different raw header')
  self.assertEqual(d['id'],again['id']);self.assertEqual(len(store.all_rows('datasets')),1);self.assertEqual(len(store.frame(store.get('datasets',d['id']))),520)
 def test_paper_holdings_cash_and_atomic_overspend(self):
  d=self.seed('nse');body={'dataset_id':d['id'],'qty':100,'side':'sell'};self.assertEqual(self.client.post('/api/paper',json=body).status_code,422)
  body.update(side='buy',qty=2000)
  def buy():return self.client.post('/api/paper',json=body).status_code
  with ThreadPoolExecutor(max_workers=2) as pool:codes=list(pool.map(lambda _:buy(),range(2)))
  self.assertEqual(sorted(codes),[200,422]);self.assertGreaterEqual(self.client.get('/api/state').json()['paper']['cash'],0)
  body.update(side='sell',qty=10);r=self.client.post('/api/paper',json=body);self.assertEqual(r.status_code,200);self.assertIsNotNone(r.json()['events'][0]['realized_pnl'])
 def test_import_api_and_forecast_seller_binding(self):
  meta={'kind':'seller','city':'Hyderabad','product':'Tomato','market':'Test','source':'Test','unit':'kg'}
  r=self.client.post('/api/import',data={'metadata':json.dumps(meta)},files={'file':('x.csv',b'date,price\n2025-01-01,30\n2025-01-02,32','text/csv')});self.assertEqual(r.status_code,200)
  id=r.json()['id'];self.assertEqual(self.client.get('/api/datasets/'+id).status_code,200);self.assertEqual(self.client.post('/api/forecast',json={'dataset_id':id,'horizon':1}).status_code,422)
  stock=self.seed('nse');self.assertEqual(self.client.post('/api/seller/compare',json={'dataset_id':stock['id'],'quantity':100,'cost':10,'price':15,'future_price':16}).status_code,422)
 def test_current_offer_needs_no_future_scenario(self):
  d=self.seed();body={'dataset_id':d['id'],'quantity':500,'cost':10,'price':15,'transport':300}
  r=self.client.post('/api/seller/now',json=body);self.assertEqual(r.status_code,200);self.assertEqual(r.json()['now']['profit'],2200)
  self.assertEqual(self.client.post('/api/seller/compare',json=body).status_code,422)
  body.update(second_price=16,second_transport=400);r=self.client.post('/api/seller/now',json=body);self.assertEqual(r.json()['second_difference'],400)
 def test_official_csv_aliases_and_stale_saved_run(self):
  m={'symbol':'TCS','source':'Test','resolution':'1D','adjustment':'raw','instrument_type':'Equity'}
  f,_=data.parse(b'CH_TIMESTAMP,CH_OPENING_PRICE,CH_TRADE_HIGH_PRICE,CH_TRADE_LOW_PRICE,CH_CLOSING_PRICE,CH_TOT_TRADED_QTY\n02-Jan-2025,10,11,9,10,5000', 'nse',m)
  self.assertEqual(f.volume.iloc[0],5000);self.assertEqual(m['symbol'],'TCS-EQ')
  d=self.seed();run=store.save('runs',{'type':'forecast','dataset_id':d['id'],'actionable':True,'reasons':[]})
  r=self.client.get('/api/datasets/'+d['id']).json();self.assertFalse(r['forecast']['actionable']);self.assertIn('Latest source observation is now stale.',r['forecast']['reasons']);self.assertTrue(store.get('runs',run['id'])['actionable'])
 def test_intrabar_stop_order_and_next_open_signal_exit(self):
  f=frame(kind='nse');start=int(len(f)*.7);f.loc[start,['open','close','price']]=30;f.loc[start,['low','high']]=[20,40]
  fake=f.assign(ema_fast=2.,ema_slow=1.,macd=2.,macd_signal=1.,atr=1.,rsi=40.,resistance=100.,support=1.)
  with patch('backend.nse.indicators',return_value=fake):
   result=nse.backtest(f,{'fee':0,'cost_bps':0,'slippage_bps':0})
  self.assertEqual(result['trades'][0]['entry_time'],f.date.iloc[start].isoformat());self.assertIn('stop first',result['trades'][0]['reason'].lower());self.assertEqual(result['trades'][0]['exit'],28)
  f=frame(kind='nse');f.loc[start:,'open']=30;f.loc[start:,'close']=30;f.loc[start:,'low']=29.5;f.loc[start:,'high']=30.5
  f.loc[start+1,['low','high']]=[20,40];fake=f.assign(ema_fast=2.,ema_slow=1.,macd=2.,macd_signal=1.,atr=1.,rsi=40.,resistance=100.,support=1.);fake.loc[start,'macd']=0
  with patch('backend.nse.indicators',return_value=fake):
   result=nse.backtest(f,{'fee':0,'cost_bps':0,'slippage_bps':0})
  self.assertEqual(result['trades'][0]['reason'],'Signal exit at next open');self.assertEqual(result['trades'][0]['exit'],30)
 def test_legacy_migration_is_readonly_idempotent_and_preserves_totals(self):
  import sqlite3
  from migrate_legacy import migrate
  old=Path(self.tmp.name)/'legacy.sqlite';base={'city':'Hyderabad','product':'Tomato','market':'Test','variety':'Local','grade':'A','basis':'wholesale','unit':'kg','source':'Test'}
  with sqlite3.connect(old) as c:
   c.execute('CREATE TABLE observations(payload TEXT)');c.execute('CREATE TABLE sales(payload TEXT)')
   for product in ['Tomato','TCS-EQ']:
    for date in ['2025-01-01','2025-01-02']:c.execute('INSERT INTO observations VALUES(?)',(json.dumps({**base,'product':product,'date':date,'price':30}),))
   sale={'id':'old-1','base_unit':'kg','quantity_base':500,'saleable':490,'revenue':7350,'purchase':5000,'expenses':300,'profit':2050,'break_even':5300/490,'buyer':'Test buyer','product':'Tomato','city':'Hyderabad','date':'2025-01-02'}
   c.execute('INSERT INTO sales VALUES(?)',(json.dumps(sale),))
  before=old.read_bytes();report=migrate(old);migrate(old);self.assertEqual(old.read_bytes(),before);self.assertEqual(report['histories'],1);self.assertEqual(len(report['skipped']),1);self.assertEqual(len(store.all_rows('datasets')),1);self.assertEqual(len(store.all_rows('sales')),1);self.assertEqual(store.all_rows('sales')[0]['result']['profit'],2050)
 def test_official_source_adapter_observed_contract(self):
  bars=[]
  for t in pd.date_range('2025-01-02 09:19:59',periods=4,freq='5min'):
   bars.append({'time':int(t.tz_localize('UTC').timestamp()*1000),'open':30,'high':31,'low':29,'close':30,'volume':5000})
  lookup=Mock();lookup.json.return_value={'status':True,'data':[{'symbol':'TCS-EQ','scripcode':'11536','type':'Equity'}]};ohlc=Mock();ohlc.json.return_value={'status':True,'data':bars};ohlc.content=b'official fixture'
  with patch('backend.nse.requests.Session') as Session:
   Session.return_value.get.side_effect=[lookup,ohlc];m,f,q,raw=nse.fetch_official('TCS','5',240)
   self.assertEqual(f.date.iloc[0].tz_convert('Asia/Kolkata').strftime('%H:%M'),'09:15');self.assertTrue(m['source_verified']);self.assertEqual(len(f),4)
   import base64
   params=Session.return_value.get.call_args_list[1].kwargs['params'];self.assertTrue(base64.b64decode(params['token']).decode().startswith('11536-'));self.assertEqual(params['timeInterval'],300)

if __name__=='__main__':unittest.main()
