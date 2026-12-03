"""Historical cash-only replay using Backtrader's next-bar market-order simulator."""
import math
from numbers import Integral

import backtrader as bt
import numpy as np
import pandas as pd

from .nse import indicators


RULE_NAMES = {
    "cross": "10 and 30 closing-price averages",
    "trend": "Follow a rising trend",
    "breakout": "Buy a high-volume breakout",
    "pullback": "Buy a dip in an uptrend",
}


class ReplayCosts(bt.CommInfoBase):
    params = (("fee", 0.0), ("rate", 0.0), ("stocklike", True))

    def _getcommission(self, size, price, pseudoexec):
        return self.p.fee + abs(size) * price * self.p.rate if size else 0.0


class ReplayTrader(bt.Strategy):
    params = (
        ("signals", None), ("first", 0), ("last", 0), ("shares", 1), ("dates", ()),
    )

    def __init__(self):
        self.fills = []
        self.curve = []
        self.rejected = 0

    def next(self):
        index = len(self.data) - 1
        if index < self.p.first:
            return
        self.curve.append({"date": self.p.dates[index], "equity": self.broker.getvalue()})
        if index > self.p.last:
            return
        # Today's close produces a decision. This market order can fill tomorrow.
        hold = index < self.p.last and (self.p.signals is None or self.p.signals[index])
        if hold and not self.position:
            self.buy(size=self.p.shares)
        elif not hold and self.position:
            self.close()

    def notify_order(self, order):
        if order.status == order.Completed:
            index = len(self.data) - 1
            self.fills.append({
                "date": self.p.dates[index], "index": index,
                "side": "buy" if order.isbuy() else "sell",
                "price": order.executed.price, "shares": abs(order.executed.size),
                "fee": order.executed.comm,
            })
        elif order.status in (order.Margin, order.Rejected, order.Canceled, order.Expired):
            self.rejected += 1


class WindowCross(bt.strategies.SMA_CrossOver):
    """Use upstream crossover entries/exits, warm up first and close at the replay boundary."""
    params = (("start_index", 0), ("end_index", 0))

    def next(self):
        i = len(self.data)-1
        if i == self.p.end_index:
            if self.position:
                self.close()
        elif self.p.start_index <= i < self.p.end_index:
            super().next()


def _signals(history, rule):
    technical = indicators(history, fast=10, slow=50)
    if rule == "trend":
        active = (technical.ema_fast > technical.ema_slow) & (technical.macd > technical.macd_signal)
    elif rule == "breakout":
        if "volume" not in history or history.volume.dropna().empty:
            raise ValueError("The breakout rule needs recorded trading volume.")
        prior_volume = history.volume.shift().rolling(20).mean()
        active = (technical.close > technical.resistance) & (prior_volume > 0) & (
            history.volume >= 1.2 * prior_volume
        )
    else:
        active = (technical.rsi < 30) & (technical.close > technical.sma_50)
    return active.fillna(False).to_numpy(dtype=bool)


def compare_replay(frame, buy_index, sell_index, rule="trend", shares=1, capital=100000,
                   fee=20, cost_bps=10, slippage_bps=5):
    """Indices refer to completed decision bars in the ascending saved dataset."""
    if any(isinstance(i, bool) or not isinstance(i, Integral) for i in (buy_index, sell_index, shares)):
        raise ValueError("Enter whole-number decision bars and shares.")
    if not 0 <= buy_index < sell_index < len(frame) - 1:
        raise ValueError("Choose a sell decision after buying and leave one later bar for the exit fill.")
    if rule not in RULE_NAMES:
        raise ValueError("Choose a listed replay rule.")
    if shares <= 0 or not all(math.isfinite(x) for x in (capital, fee, cost_bps, slippage_bps)):
        raise ValueError("Check shares, capital and trading costs.")
    if capital <= 0 or fee < 0 or not 0 <= cost_bps < 10000 or not 0 <= slippage_bps < 10000:
        raise ValueError("Use positive cash and non-negative costs below the order value.")

    history = frame.iloc[:sell_index + 2].reset_index(drop=True).copy()
    required = ["open", "high", "low", "close"]
    if not set(required + ["date"]).issubset(history):
        raise ValueError("The replay needs dates and complete open, high, low and close prices.")
    history["date"] = pd.to_datetime(history.date, utc=True, errors="coerce")
    if history.date.isna().any() or history.date.duplicated().any() or not history.date.is_monotonic_increasing:
        raise ValueError("Use unique candle times in ascending order.")
    prices = history[required].apply(pd.to_numeric, errors="coerce")
    if (not np.isfinite(prices).all().all() or (prices <= 0).any().any()
            or (prices.low > prices[["open","close"]].min(axis=1)).any()
            or (prices.high < prices[["open","close"]].max(axis=1)).any()):
        raise ValueError("Check missing or inconsistent candle prices.")
    history[required] = prices
    if "volume" in history:
        history["volume"] = pd.to_numeric(history.volume, errors="coerce")
        reported = history.volume.dropna()
        if not np.isfinite(reported).all() or (reported < 0).any():
            raise ValueError("Check the trading volume.")
    signals = None if rule == "cross" else _signals(history, rule)
    # Indicators need earlier candles. The broker only needs bars in this replay.
    window = history.iloc[buy_index:].copy()
    dates = tuple(window.date.map(pd.Timestamp.isoformat))
    window.index = window.date.dt.tz_convert("UTC").dt.tz_localize(None)
    window = window.drop(columns="date")
    def simulate(active):
        engine = bt.Cerebro(stdstats=False)
        engine.broker.setcash(float(capital))
        engine.broker.addcommissioninfo(ReplayCosts(fee=fee, rate=cost_bps/10000))
        engine.broker.set_slippage_perc(slippage_bps/10000, slip_open=True, slip_match=True, slip_out=False)
        # Affordability is checked at the actual opening fill including commission.
        engine.broker.set_checksubmit(False)
        engine.adddata(bt.feeds.PandasData(dataname=window))
        engine.addstrategy(ReplayTrader, first=0, last=sell_index-buy_index, shares=int(shares),
                           signals=active, dates=dates)
        trader = engine.run(runonce=False)[0]
        for fill in trader.fills:
            fill["index"] += buy_index
        cash = engine.broker.getcash()
        if trader.position or cash < 0:
            raise ValueError("The selected lot or fees exceed the available replay cash.")
        return {"pnl": cash-capital, "end_cash": cash, "return_pct": (cash/capital-1)*100,
                "trades": len(trader.fills)//2, "fills": trader.fills, "curve": trader.curve,
                "rejected_orders": trader.rejected}

    student = simulate(None)
    if student["trades"] != 1 or student["fills"][0]["index"] != buy_index+1:
        raise ValueError("The lot exceeds available cash at the next open after fees. Reduce the share count.")
    if rule == "cross":
        engine = bt.Cerebro(stdstats=False)
        engine.broker.setcash(float(capital))
        engine.broker.addcommissioninfo(ReplayCosts(fee=fee, rate=cost_bps/10000))
        engine.broker.set_slippage_perc(slippage_bps/10000, slip_open=True)
        engine.broker.set_checksubmit(False)
        engine.addsizer(bt.sizers.FixedSize, stake=shares)
        engine.adddata(bt.feeds.PandasData(dataname=history.set_index("date")))
        engine.addstrategy(WindowCross,start_index=buy_index,end_index=sell_index)
        class Ledger(bt.Analyzer):
            def start(self):
                self.fills, self.curve, self.rejected = [], [], 0
            def next(self):
                i=len(self.data)-1
                if i>=buy_index:self.curve.append(dict(date=history.date.iloc[i].isoformat(),equity=self.strategy.broker.getvalue()))
            def notify_order(self,order):
                if order.status in (order.Margin,order.Rejected):self.rejected+=1
                if order.status==order.Completed:
                    i=len(self.data)-1
                    self.fills.append(dict(date=history.date.iloc[i].isoformat(),index=i,side="buy" if order.isbuy() else "sell",price=order.executed.price,shares=abs(order.executed.size),fee=order.executed.comm))
        engine.addanalyzer(Ledger,_name="ledger")
        ledger=engine.run(runonce=False)[0].analyzers.ledger
        cash=engine.broker.getcash()
        comparison=dict(pnl=cash-capital,end_cash=cash,return_pct=(cash/capital-1)*100,trades=len(ledger.fills)//2,fills=ledger.fills,curve=ledger.curve,rejected_orders=ledger.rejected)
    else:
        comparison = simulate(signals[buy_index:])
    return {"student": student, "strategy": comparison, "rule": rule, "rule_name": RULE_NAMES[rule],
            "buy_index": buy_index, "sell_index": sell_index, "entry_index": buy_index+1,
            "exit_index": sell_index+1, "capital": capital, "shares": shares,
            "engine": "Backtrader " + bt.__version__}
