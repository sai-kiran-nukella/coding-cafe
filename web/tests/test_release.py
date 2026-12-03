import unittest
from unittest.mock import Mock, patch
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from backend import nse_source, data
from backend.app import app
from backend.nn import Net
from backend.research import compare
from test_core import frame


class Release(unittest.TestCase):
    def test_fifteen_minute_bars_require_unique_complete_inputs(self):
        now = pd.Timestamp('2026-11-30 18:00',tz=nse_source.IST)
        times = pd.date_range('2026-11-30 09:15', periods=9,freq='5min',tz=nse_source.IST)
        rows = pd.DataFrame(dict(stamp=times,open=10.,high=12.,low=9.,close=11.,volume=25))
        rows = pd.concat([rows.drop(4),rows.iloc[[6]].assign(high=13.),rows.iloc[[0]]])
        bars,stats = nse_source.intraday(rows,5,15,100,now)
        self.assertEqual(len(bars),1)
        self.assertEqual(bars.volume.iloc[0],75)
        self.assertEqual(stats['incomplete_or_invalid_buckets'],2)
        self.assertEqual(stats['identical_source_duplicates_removed'],1)

    def test_daily_export_aliases_and_grouped_indian_volume(self):
        raw=b'Symbol  ,Series ,Date ,Open Price  ,High Price,Low Price,Close Price,Total Traded Quantity\nTCS,EQ,03-Nov-2026,10,12,9,11,"2,25,019"\n'
        d,_=data.parse(raw,'nse',dict(symbol='TCS-EQ',source='NSE',resolution='1D'))
        self.assertEqual(d.volume.iloc[0],225019)

    def test_fetch_reports_upstream_failures_separately(self):
        client=TestClient(app)
        with patch('backend.app.nse.fetch_official',side_effect=nse_source.SourceError('NSE timed out',504)):
            self.assertEqual(client.post('/api/nse/fetch',json={'symbol':'TCS-EQ'}).status_code,504)
            self.assertEqual(client.post('/api/nse/fetch',json={'resolution':'other'}).status_code,422)

    def test_network_loss_matches_clipped_gradient_objective(self):
        net=Net((1,1),seed=1,l2=0)
        net.W[0].fill(0)
        loss=net.step(np.zeros((2,1)),np.array([[1.],[4.]]),0,delta=2.)
        self.assertAlmostEqual(loss,(.5+6.)/2)

    def test_holdout_cannot_change_strategy_choice(self):
        f=frame(kind='nse');p=dict(capital=100000)
        a=compare(f,p)
        f.loc[int(len(f)*.7):,'close'] *= 1.1
        b=compare(f,p)
        self.assertEqual(a['selected'],b['selected'])
        self.assertEqual([x['score'] for x in a['rows']],[x['score'] for x in b['rows']])
        self.assertTrue(all(len(x['equity'])==len(a['rows'][0]['equity']) for x in a['rows']))
