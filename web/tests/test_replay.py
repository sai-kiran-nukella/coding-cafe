import unittest

import numpy as np
import pandas as pd

from backend.replay import compare_replay


def candles():
    opens = np.arange(10, 155, dtype=float)
    return pd.DataFrame({"date": pd.date_range("2021-01-01",periods=len(opens),tz="UTC"),
                         "open": opens, "high": opens+2, "low": opens-2, "close": opens+.8,
                         "volume": np.full(len(opens),100000)})


class ReplayTests(unittest.TestCase):
    def test_market_fills_carry_two_fees_and_opening_slippage(self):
        result = compare_replay(candles(), 50, 70, shares=10, fee=2, cost_bps=10, slippage_bps=5)
        buy, sell = result["student"]["fills"]
        self.assertAlmostEqual(buy["price"], 61*1.0005)
        self.assertAlmostEqual(sell["price"], 81*.9995)
        self.assertEqual([buy["index"], sell["index"]], [51, 71])
        fees = 4 + 10*(buy["price"]+sell["price"])*.001
        self.assertAlmostEqual(buy["fee"]+sell["fee"],fees)
        self.assertAlmostEqual(result["student"]["pnl"],10*(sell["price"]-buy["price"])-fees)
        self.assertAlmostEqual(result["student"]["curve"][-1]["equity"], result["student"]["end_cash"])

    def test_oversized_or_ambiguous_orders_rejected(self):
        for buy, sell, shares in [(3,5,0),(3,5,1e3),(3,5,10000),(4,4,1),(2,144,1)]:
            with self.subTest(buy=buy,sell=sell,shares=shares),self.assertRaises(ValueError):
                compare_replay(candles(),buy,sell,capital=100,shares=shares)

    def test_bad_candles_rejected(self):
        bars=candles()
        bars.loc[50,"high"]=1
        with self.assertRaises(ValueError):
            compare_replay(bars,50,70)

    def test_causality_rules_and_same_exit_cutoff(self):
        bars=candles()
        bars["close"] += np.sin(np.arange(len(bars))/3)*.8
        full=compare_replay(bars,54,130,fee=0)
        changed=bars.copy()
        changed.loc[100:,["open","high","low","close"]] *= 1.5
        revised=compare_replay(changed,54,130,fee=0)
        early=lambda r:[v for v in r["strategy"]["fills"] if v["index"]<100]
        self.assertTrue(early(full))
        self.assertEqual(early(full),early(revised))
        for rule in ["trend","pullback","breakout"]:
            result=compare_replay(bars,54,130,rule=rule)
            self.assertEqual(result["strategy"]["curve"][0]["date"],result["student"]["curve"][0]["date"])
            self.assertEqual(result["strategy"]["curve"][-1]["date"],result["student"]["curve"][-1]["date"])
            self.assertTrue(all(55<=f["index"]<=131 for f in result["strategy"]["fills"]))

if __name__ == "__main__":
    unittest.main()
