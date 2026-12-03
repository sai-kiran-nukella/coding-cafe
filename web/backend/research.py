"""Fixed paper strategies: choose on development data, report every holdout result."""
from .nse import backtest

RULES = [
    ('trend', 'Trend following', 'Enter when the 10-bar EMA exceeds the 50-bar EMA and MACD exceeds its signal.', dict(strategy='ema', fast=10, slow=50)),
    ('breakout', 'Volume breakout', 'Enter above the previous 20-bar high on at least 1.2 times average volume.', dict(strategy='breakout', volume_min=1.2)),
    ('pullback', 'Uptrend pullback', 'Enter when RSI falls below 30 while the price remains above its 50-bar average.', dict(strategy='rsi', trend_period=50)),
]

def compare(frame, settings):
    if len(frame) < 360:
        raise ValueError('Compare strategies with at least 360 completed candles. Try a longer daily history.')
    cut = int(len(frame) * .70)
    development = frame.iloc[:cut]
    results = []
    for key, name, rule, entry in RULES:
        if key == 'breakout' and ('volume' not in frame or frame.volume.iloc[:cut].dropna().empty):
            results.append(dict(key=key, name=name, rule=rule, unavailable='Volume was unavailable in development.'))
            continue
        params = {**settings, 'trend_period':0, 'rsi_max':100, 'volume_min':0, 'fast':10, 'slow':50, **entry}
        trial = backtest(development, params, start_fraction=.5)
        results.append(dict(key=key, name=name, rule=rule, params=params,
                            development_return=trial['return_pct'], development_trades=trial['trade_count'],
                            score=trial['return_pct'] - .5*trial['max_drawdown_pct']))
    eligible = [r for r in results if r.get('development_trades',0)>=3 and r['score']>0]
    leader = max(eligible, key=lambda r:r['score'])['key'] if eligible else None
    for row in results:
        if 'params' not in row:
            continue
        test = backtest(frame, row['params'])
        row.update(net_return=test['return_pct'], drawdown=test['max_drawdown_pct'], trades=test['trade_count'],
                   profit=test['net_profit'], equity=[{'date':v['date'],'equity':v['equity']} for v in test['equity']])
    return {'rows':results, 'selected':leader, 'start':frame.date.iloc[cut].isoformat(), 'end':frame.date.iloc[-1].isoformat(),
            'development_end':development.date.iloc[-1].isoformat(), 'capital':settings['capital']}
