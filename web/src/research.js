import {esc, date, money, table, notice} from './ui.js';

const percent = n => n.toFixed(2) + '%';


export function study(s) {
  const report = s.comparison;
  const ready = s.data.count >= 360;
  const control = s.preview && !report ? 'Explore a precomputed comparison using the default costs.' :
    !ready ? 'Use at least 360 candles. A longer daily history usually works.' : '';
  const head = `<div class="card-head"><div><h2>Which rules held up?</h2><p>Compare three paper strategies on this equity with the same starting cash and trading costs.</p></div></div>`;
  if (!report) return `<section class="card">${head}<button class="btn primary" data-action="compare-strategies" ${!ready || s.pending?'disabled':''}>Compare paper strategies</button>${control?`<p>${esc(control)}</p>`:''}</section>`;
  const eligible = report.rows.filter(row => !row.unavailable);
  const leader = eligible.find(row => row.key === report.selected);
  let finding = 'No rule passed the development check.';
  if (leader) {
    finding = `${leader.name} led in development. ${leader.trades < 3 ? 'Too few later trades to judge it.' :
      leader.net_return <= 0 ? 'It lost money after costs in the later test.' : 'It also finished ahead of starting cash in the later test.'}`;
  }
  const gains=eligible.map(r=>r.profit);
  const scale=Math.max(1,...gains.map(Math.abs));
  return `<section class="card">${head}${notice(finding)}<p>Starting cash ${money(report.capital)} · Test period ${esc(date(report.start))} to ${esc(date(report.end))}</p>
    ${table(['Paper strategy','After-cost return','Largest fall','Closed trades'],report.rows.map(r=>[esc(r.name),r.unavailable?esc(r.unavailable):percent(r.net_return),r.unavailable?'—':percent(r.drawdown),r.trades??'—']))}
    <h3>Profit after costs</h3>${eligible.map((r,i)=>`<div class="gain-row"><span>${esc(r.name)}</span><span class="gain-track"><i style="left:${gains[i]<0?50-50*Math.abs(gains[i])/scale:50}%;width:${50*Math.abs(gains[i])/scale}%;background:${gains[i]<0?'#ae5546':'#28765b'}"></i></span><strong>${money(gains[i])}</strong></div>`).join('')}
    <details><summary>Rules and how the comparison works</summary>${report.rows.map(r=>`<p><strong>${esc(r.name)}</strong> · ${esc(r.rule)}</p>`).join('')}
    <p>We chose a rule using the first 70% of history. It needed three trades and a positive score after subtracting half its largest percentage fall from its return. The chart shows the remaining 30%. Fees and slippage are included. Historical results can change in another period.</p></details></section>`;
}

export function pattern(l) {
  if (l.sma_50 == null || l.rsi == null || l.atr == null) return '';
  const delta = (l.close/l.sma_50-1)*100;
  const band = l.resistance != null && l.close > l.resistance ? 'closed above the previous 20-bar high' :
    l.support != null && l.close < l.support ? 'closed below the previous 20-bar low' : 'stayed inside its previous 20-bar range';
  return `<p>The last close was ${Math.abs(delta).toFixed(1)}% ${delta>=0?'above':'below'} its 50-bar average and ${band}. The average true range over 14 bars was ${money(l.atr)}.</p>`;
}
