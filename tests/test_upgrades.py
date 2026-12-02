import io,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
import numpy as np,pandas as pd
from fastapi.testclient import TestClient
from backend.app import app
from backend import data,inspection,units,economics,defaults,store,nse,forecast
from test_core import frame

class Upgrades(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'PRICEWISE_DB':str(Path(self.tmp.name)/'db.sqlite3')});self.env.start();self.client=TestClient(app)
 def tearDown(self):self.env.stop();self.tmp.cleanup()
 def milk(self):
  f=frame();m={'kind':'seller','product':'Milk','city':'Hyderabad','market':'Dairy records','source':'Own milk records','unit':'litre','base_unit':'litre','quality':data.quality(f,'seller'),'raw_base64':''};return store.dataset(m,f,b''),f
 def test_inspection_finds_stated_units_and_product_suggestion_is_explicit(self):
  a=inspection.inspect(b'date,price,product,unit\n2025-01-01,60,Milk,litres\n');self.assertEqual(a['unit'],'litre');self.assertFalse(a['unit_needs_confirmation'])
  b=inspection.inspect(b'date,price\n2025-01-01,60\n',product='Milk');self.assertEqual(b['unit'],'litre');self.assertTrue(b['unit_needs_confirmation'])
  c=inspection.inspect(b'date,price\n2025-01-01,60\n',product='Unlisted item');self.assertIsNone(c['unit'])
 def test_header_units_normalize_count_and_volume_without_weight_conversion(self):
  m={'product':'Eggs','city':'Hyderabad','market':'Test','source':'Own','unit':'auto'}
  f,_=data.parse(b'date,price per dozen\n2025-01-01,72\n','seller',m);self.assertEqual(f.price.iloc[0],6);self.assertEqual(m['base_unit'],'piece')
  m.update(product='Milk',unit='auto');f,_=data.parse(b'date,price per litre\n2025-01-01,60\n','seller',m);self.assertEqual(f.price.iloc[0],60);self.assertEqual(m['base_unit'],'litre')
  with self.assertRaises(ValueError):data.parse(b'date,price per litre,unit\n2025-01-01,60,kg\n','seller',m)
 def test_volume_profit_and_buyer_specific_charges(self):
  d,_=self.milk();p={'dataset_id':d['id'],'quantity':100,'unit':'litre','cost':40,'price':50,'transport':100,'second_price':52,'second_transport':150,'second_fee':60,'second_other':20}
  r=self.client.post('/api/seller/now',json=p);self.assertEqual(r.status_code,200);r=r.json();self.assertEqual(r['now']['profit'],900);self.assertEqual(r['now']['base_unit'],'litre');self.assertNotIn('quantity_kg',r['now']);self.assertEqual(r['second_difference'],70)
  self.assertEqual(self.client.post('/api/seller/now',json={**p,'unit':'kg'}).status_code,422)
 def test_unknown_storage_is_not_inferred_from_price_and_recorded_outcomes_are_used(self):
  d,f=self.milk();a=defaults.suggest(d,f,[]);self.assertIsNone(a['storage']);self.assertIsNone(a['future_lost']);self.assertIsNone(a['shelf'])
  sales=[{'stock':'Milk','city':'Hyderabad','date':f'2025-01-0{i+1}','inputs':{'unit':'litre','quantity':100,'cost':40},'storage_observation':{'days':2,'cost_total':20+i*2,'lost':1+i}} for i in range(3)]
  b=defaults.suggest(d,f,sales);changed=f.copy();changed['price']*=3;c=defaults.suggest(d,changed,sales);self.assertEqual(b['storage'],11);self.assertEqual(b['storage'],c['storage']);self.assertEqual(b['future_lost'],2);self.assertIsNone(b['shelf'])
 def test_default_learner_needs_confirmed_records_and_temporal_validation(self):
  d,f=self.milk();sales=[]
  for i in range(32):
   qty=100+(i%5)*50;days=1+i%3;storage=(qty**.6)*days;lost=qty*(.01+.003*days)
   sales.append({'stock':'Milk','city':'Hyderabad','date':str(pd.Timestamp('2024-01-01')+pd.Timedelta(days=i)),'inputs':{'unit':'litre','quantity':qty,'cost':40},'storage_observation':{'days':days,'cost_total':storage*days,'lost':lost}})
  r=defaults.suggest(d,f,sales);self.assertEqual(r['learning']['records'],32);self.assertEqual(r['learning']['holdout_records'],8);self.assertIsNotNone(r['learning']['validation_mae']);self.assertGreaterEqual(r['storage'],0)
 def test_sample_download_inspect_import_and_storage_outcome_persistence(self):
  raw=self.client.get('/api/sample/seller?product=Milk').content
  r=self.client.post('/api/inspect',data={'kind':'seller'},files={'file':('milk.csv',raw,'text/csv')});self.assertEqual(r.status_code,200);info=r.json();self.assertEqual(info['unit'],'litre');self.assertTrue(info['synthetic'])
  m={**info['metadata'],'kind':'seller','unit':info['unit'],'source':'Synthetic fixture','synthetic':True}
  d=self.client.post('/api/import',data={'metadata':json.dumps(m)},files={'file':('milk.csv',raw,'text/csv')});self.assertEqual(d.status_code,200);d=d.json();self.assertTrue(d['quality']['ready'])
  body={'inputs':{'dataset_id':d['id'],'quantity':100,'unit':'litre','cost':40,'price':60},'buyer':'Dairy buyer','stock':'Milk','city':'Hyderabad','date':'2025-01-02','storage_observation':{'days':2,'cost_total':120,'lost':2}}
  r=self.client.post('/api/sales',json=body);self.assertEqual(r.status_code,200);self.assertEqual(r.json()['storage_observation']['cost_total'],120)
  body['storage_observation']['days']=0;self.assertEqual(self.client.post('/api/sales',json=body).status_code,422)
 def test_official_company_directory_search_filters_unsupported_series(self):
  response=Mock();response.text='SYMBOL,NAME OF COMPANY, SERIES\nTCS,Tata Consultancy Services,EQ\nTATAOTHER,Tata Other,BE\n'
  with patch.object(nse,'_MASTER_CACHE',None),patch.object(nse,'_SEARCH_CACHE',{}),patch('backend.nse.requests.get',return_value=response):
   r=nse.search('Tata consultancy');self.assertEqual([v['symbol'] for v in r['results']],['TCS-EQ']);self.assertIn('nseindia.com',r['source'])
 def test_multiscale_features_and_indicators_are_causal(self):
  f=frame(kind='nse');a,names=forecast.matrix(f);self.assertIn('gap_ma200',names);self.assertIn('gap_ema10',names);self.assertIn('volume_relative20',names)
  changed=f.copy();changed.loc[400:,['open','high','low','close','price']]*=1.2;b,_=forecast.matrix(changed);np.testing.assert_array_equal(a[:400],b[:400]);out=nse.indicators(f);self.assertAlmostEqual(out.sma_200.iloc[250],f.close.iloc[51:251].mean())
 def test_strategy_optimization_cannot_choose_using_final_test(self):
  f=frame(n=1600,kind='nse');a=nse.optimize(f,{'fee':0,'cost_bps':0,'slippage_bps':0});changed=f.copy();changed.loc[1200:,['open','high','low','close','price']]*=1.2;b=nse.optimize(changed,{'fee':0,'cost_bps':0,'slippage_bps':0});self.assertEqual(a['selection']['selected_params'],b['selection']['selected_params']);self.assertEqual(a['selection']['candidates'],b['selection']['candidates']);self.assertLess(a['selection']['development_end'],a['start'])
 def test_daily_collision_is_resolved_only_by_official_archive_match(self):
  from backend import archives
  date=pd.Timestamp('2026-06-24',tz='Asia/Kolkata').tz_convert('UTC');f=pd.DataFrame({'date':[date,date],'open':[2059.6,2061.],'high':[2059.6,2120.7],'low':[2059.6,2061.],'close':[2059.6,2109.],'volume':[1833289,4747277]})
  official=pd.DataFrame({'symbol':['TCS'],'series':['EQ'],'open':[2061.],'high':[2120.7],'low':[2061.],'close':[2109.],'volume':[4747277]})
  with patch('backend.archives.official_day',return_value=(official,{'date':'2026-06-24','url':'https://nsearchives.nseindia.com/test.csv.zip','archive_sha256':'test'})):
   resolved,evidence=archives.resolve(f,'TCS-EQ');self.assertEqual(len(resolved),1);self.assertEqual(resolved.close.iloc[0],2109);self.assertEqual(len(evidence),1)
   official['close']=2200
   with self.assertRaises(ValueError):archives.resolve(f,'TCS-EQ')
 def test_synthetic_stocks_never_enter_research_shortlist(self):
  f=frame(kind='nse');m={'kind':'nse','symbol':'TCS-EQ','source':'Synthetic','synthetic':True,'resolution':'1D','instrument_type':'Equity'};d=store.dataset(m,f,b'');store.save('runs',{'dataset_id':d['id'],'type':'forecast','skill':.8,'coverage':.9,'actionable':True});self.assertEqual(self.client.get('/api/nse/shortlist').json()['results'],[])

if __name__=='__main__':unittest.main()
