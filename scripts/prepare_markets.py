"""Rebuild bundled seller history: python -m pip install openpyxl && python scripts/prepare_markets.py"""
import json
import statistics
import numpy as np
from datetime import date
from collections import defaultdict
from pathlib import Path
from openpyxl import load_workbook

root = Path(__file__).resolve().parents[1]
book = load_workbook(next((root/'examples').glob('*.xlsx')), read_only=True, data_only=True)
groups = defaultdict(lambda: defaultdict(list))
skipped = 0
for sheet in book:
    rows = iter(sheet.values)
    assert next(rows) == ('DDate','AmcName','CommName','VarityName','Arrivals','Price')
    for day, market, item, variety, arrivals, price in rows:
        if price <= 0 or arrivals < 0:
            skipped += 1
            continue
        groups[market,item,variety][day.date().isoformat()].append((price,arrivals))
def outlook(rows):
    # At each origin, only completed reports contribute to the next estimate.
    if len(rows) < 100 or (date.fromisoformat(rows[-1][0])-date.fromisoformat(rows[-30][0])).days > 60:
        return None
    prices = np.array([r[1] for r in rows])
    volume = np.log1p([r[2] for r in rows])
    forecasts = []
    for i in range(20,len(rows)):
        window = prices[i-6:i+1]
        level = np.median(window)
        candidates = [prices[i], level]
        # Match earlier reports by current price and arrivals, then use their observed next-day changes.
        prior = np.arange(max(0,i-90),i)
        distance = abs(np.log(prices[prior]/prices[i])) + abs(volume[prior]-volume[i])*.25
        neighbours = prior[np.argsort(distance)[:7]]
        candidates.append(prices[i]*np.median(prices[neighbours+1]/prices[neighbours]))
        forecasts.append(candidates)
    estimates = np.asarray(forecasts)
    errors = abs(estimates[:-1]-prices[21:,None])
    cut = len(errors)//2
    chosen = int(np.argmin(errors[:cut].mean(axis=0)))
    later = errors[cut:]
    return dict(price=round(estimates[-1,chosen],2), method=['Latest price','Seven-report median','Similar price and arrivals'][chosen],
                error=round(later[:,chosen].mean(),2), baseline=round(later[:,0].mean(),2), tests=len(later))

catalogue = []
for (market,item,variety), days in sorted(groups.items()):
    history = []
    for day, quotes in sorted(days.items()):
        volume = sum(v for _,v in quotes)
        price = sum(p*v for p,v in quotes)/volume if volume else statistics.median(p for p,_ in quotes)
        history.append([day,round(price/100,4),volume])
    dates = [date.fromisoformat(r[0]) for r in history]
    if (len(dates)<240 or len({d.month for d in dates})<12
            or max((b-a).days for a,b in zip(dates,dates[1:]))>14
            or (date(2026,11,30)-dates[-1]).days>7):
        continue
    catalogue.append(dict(market=market,item=item,variety=variety,rows=history,forecast=outlook(history)))
(root/'web/public/markets.json').write_text(json.dumps(catalogue,separators=(',',':')))
print(len(catalogue),'series;',skipped,'invalid rows;',sum(len(s['rows']) for s in catalogue),'daily observations')
