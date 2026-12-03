import {esc,date,money,chart,metric,notice,table} from './ui.js';

const rules=[['cross','Crossing averages (Backtrader)'],['breakout','High price with heavy trading'],['pullback','Short drop during a longer rise']];
const descriptions={
 cross:'Buy when the average of the last 10 closes crosses above the 30-close average. Sell when it crosses below.',
 breakout:'Buy when the close beats the previous 20 highs and volume reaches 1.2 times its prior 20-period average. Sell when either condition stops.',
 pullback:'Buy when recent losses push the 14-period strength score below 30 while price stays above its 50-close average. Sell when either condition stops.'
};
export function replayView(s){
 const d=s.data,rows=d.rows,session=s.replay,r=session?.result;
 if(rows.length<55)return notice('Choose a history with at least 55 bars for replay.');
 const index=session?.cursor??Math.max(50,rows.length-80);
 const visible=session?.result?rows:rows.slice(0,index+1);
 const start=rows.slice(50,-3).map((v,i)=>`<option value="${i+50}" ${i+50===index?'selected':''}>${esc(date(v.date))}</option>`).join('');
 const setup=`<form id="replay-start" class="form-grid three"><label class="field">Decision date<select name="start">${start}</select></label><label class="field">Rule to compare<select name="rule">${rules.map(([v,label])=>`<option value="${v}">${label}</option>`).join('')}</select></label><button class="btn primary">Open practice chart</button></form>`;
 const controls=session&&!r?`<p>Visible through <strong>${esc(date(rows[index].date))}</strong>. ${session.buy==null?'Choose when to buy one practice share.':'One practice share bought at '+money(rows[session.buy+1].open)+ ' before slippage.'}</p><div class="stack">${session.buy==null?`<button class="btn primary" data-action="replay-buy" ${index>=rows.length-2?'disabled':''}>Buy at next open</button>`:'<button class="btn primary" data-action="replay-sell">Sell at next open</button>'}<button class="btn small" data-action="replay-step" ${index>=rows.length-(session.buy==null?3:2)?'disabled':''}>Show next bar</button></div>`:'';
 const marked=r?visible.map((v,i)=>({...v,fill:r.student.fills.find(f=>f.index===i+d.count-rows.length)?.price,marker:i===session.buy+1?'Buy':i===session.cursor+1?'Sell':null})):visible;
 return `<section class="card"><h2>Paper replay</h2><p>Start with ₹1,00,000 in practice cash. Pick a rule before you see later prices. Orders fill at the next opening price with the same costs for both accounts.</p><details open><summary>How the rules trade</summary>${(session?rules.filter(v=>v[0]===session.rule):rules).map(([key,name])=>`<p><strong>${name}</strong> · ${descriptions[key]}</p>`).join('')}<p>Any open position closes at your exit. Both accounts trade one share.</p></details>${!session?setup:''}${session?`<h3>${r?'Full replay window':'Price history so far'}</h3><div class="chart">${chart(marked,[{key:'close',name:'Closing price (₹)',color:'#23765e'}],{markers:true})}</div>${controls}`:''}${r?`<div class="metrics">${metric('Your net profit',money(r.student.pnl))}${metric('Rule’s net profit',money(r.strategy.pnl))}${metric('Difference',money(r.student.pnl-r.strategy.pnl))}</div>${table(['Order','Date','Fill price','Fees'],r.student.fills.map(f=>[esc(f.side),esc(date(f.date)),money(f.price),money(f.fee)]))}<p>${esc(rules.find(v=>v[0]===session.rule)[1])} · ${r.strategy.fills.length} rule orders over the same period.</p>${r.strategy.fills.length?table(['Rule order','Execution date','Price','Fee'],r.strategy.fills.map(f=>[esc(f.side),esc(date(f.date)),money(f.price),money(f.fee)])):'<p>The rule made no completed trade in this window.</p>'}`:''}${session?'<button class="btn ghost" data-action="replay-reset">Start another replay</button>':''}</section>`;
}
