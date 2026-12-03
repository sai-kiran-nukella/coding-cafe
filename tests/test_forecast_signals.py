import unittest
import numpy as np
import pandas as pd

from backend.forecast import analyze, matrix, strategy_features
from backend.nse import indicators


def repeatable_prices(n=480):
    i = np.arange(n)
    close = 100 + 10 * np.sin(2 * np.pi * i / 16)
    opening = np.r_[close[0], close[:-1]]
    return pd.DataFrame({
        "date": pd.date_range("2022-01-01", periods=n, freq="B", tz="UTC"),
        "open": opening, "close": close, "price": close,
        "high": np.maximum(opening, close) + .25,
        "low": np.minimum(opening, close) - .25,
        "volume": 12000 + 1000 * np.cos(i),
    })


class ForecastSignalTests(unittest.TestCase):
    def test_later_bars_cannot_change_earlier_inputs(self):
        frame = repeatable_prices()
        complete, names = matrix(frame, 3)
        partial, short_names = matrix(frame.iloc[:333], 3)
        self.assertEqual(names, short_names)
        np.testing.assert_array_equal(complete[:333], partial)

    def test_only_completed_signals_contribute(self):
        frame = repeatable_prices()
        tech = indicators(frame)
        features = strategy_features(frame, tech, 3)
        end = 306
        origins = [i-3 for i in range(end-59,end+1) if features['trend_signal'].iloc[i-3]]
        realized = [np.log(frame.close.iloc[i+3]/frame.open.iloc[i+1]) for i in origins]
        self.assertGreater(len(origins), 3)
        self.assertEqual(features['trend_completed_signals'].iloc[end],len(realized))
        self.assertAlmostEqual(features['trend_prior_return'].iloc[end],np.mean(realized))

    def test_network_learns_known_cycle_on_later_bars(self):
        frame = repeatable_prices()
        report = analyze(frame, 'nse', synthetic=True, epochs=32)
        self.assertLess(report['errors']['NumPy network'], .7*report['errors']['Last price'])
        validation = [r['validation_error_pct'] for r in report['curves']]
        self.assertLess(min(validation), validation[0])
        self.assertEqual(report['test_count'],len(report['test']))
        self.assertFalse(report['actionable'])
