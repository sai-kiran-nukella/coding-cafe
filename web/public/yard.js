let catalogue;
const cash=n=>'₹'+n.toFixed(2);
class YardBrowser extends HTMLElement {
 async connectedCallback(){
  try {
   catalogue ??= fetch('/markets.json').then(r=>{if(!r.ok)throw Error();return r.json()});
   this.series=await catalogue;
   this.market=this.getAttribute('market')||'Hyderabad';this.item=this.getAttribute('item')||'Brinjal';this.qty=100;this.cost=0;this.routes={};this.draw();
  }catch{catalogue=null;this.textContent='Market history could not load. Refresh to retry.'}
 }
 draw(){
  if(!this.series.some(s=>s.item===this.item))this.item=this.series[0].item;
  const series=this.series.filter(s=>s.item===this.item);
  const s=series.find(s=>s.market===this.market)||series[0];this.market=s.market;
  const rows=s.rows,last=rows.at(-1),f=s.forecast;
  const buttons=(values,key)=>values.map(v=>`<button type="button" data-key="${key}" aria-pressed="${this[key]===v}">${v}</button>`).join('');
  const t=d=>Date.parse(d),lo=Math.min(...rows.map(r=>r[1])),hi=Math.max(...rows.map(r=>r[1]));
  const points=rows.map(([d,p])=>[(t(d)-t(rows[0][0]))/Math.max(1,t(last[0])-t(rows[0][0]))*600,100-(p-lo)/Math.max(.01,hi-lo)*96].join(',')).join(' ');
  this.innerHTML=`<section class="yard"><header><small>Telangana wholesale markets · Dec 2025 – Nov 2026</small><h1>Explore market prices</h1></header><h3>Choose your commodity</h3><div class="choices commodities">${buttons([...new Set(this.series.map(s=>s.item))].sort(),'item')}</div><section class="yard-compare"><h2>Where would this lot earn more?</h2><p>Compare the same variety on the latest date reported by all listed markets. Enter your actual costs.</p><label>Saleable quantity (kg) <input data-qty type="number" min="0.01" step="any" value="${this.qty}"></label> <label>Production cost for the lot (₹) <input data-cost type="number" min="0" step="any" value="${this.cost}"></label><div data-rank></div></section><h3>Explore one market</h3><div class="choices">${buttons(series.map(s=>s.market),'market')}</div><article><small>${s.market} · ${s.variety} variety</small><h2>${s.item} · ${cash(last[1])}/kg</h2><p>Reported ${last[0]} · Arrivals ${last[2].toLocaleString('en-IN')} quintals</p><svg viewBox="0 0 600 110" role="img" aria-label="Wholesale prices over time"><polyline points="${points}" fill="none" stroke="#247754" stroke-width="2"/></svg><p>${rows[0][0]} to ${last[0]} · ${rows.length} reporting days · Range ${cash(lo)}–${cash(hi)}/kg</p><h3>Next reported price</h3>${f?`<strong>${cash(f.price)}/kg</strong> · ${f.method}<p>On ${f.tests} later reports, the estimate missed by ${cash(f.error)}/kg on average. Repeating the last price missed by ${cash(f.baseline)}/kg.</p>`:'Recent reporting is too sparse for a tested estimate.'}${this.hasAttribute('workspace')?'<button data-work>Open selling plan and model tools</button>':''}</article><details><summary>Data and calculation</summary><p>Your Telangana workbook supplies the prices and arrivals. Prices are converted from ₹/quintal to ₹/kg. Each estimate uses earlier reports from this market and item. The first half of forecast errors selects the method, and the remaining reports measure its error. Missing dates are left open.</p></details></section>`;
  this.querySelectorAll('[data-key]').forEach(b=>b.onclick=()=>{this[b.dataset.key]=b.textContent;this.draw();[...this.querySelectorAll('[data-key]')].find(x=>x.dataset.key===b.dataset.key&&x.textContent===b.textContent)?.focus()});
  const maps=series.map(s=>new Map(s.rows.map(r=>[r[0],r[1]])));
  const common=series[0].rows.map(r=>r[0]).filter(d=>maps.every(m=>m.has(d)));
  const day=common.at(-1);
  const ranked=this.querySelector('[data-rank]');
  if(day){
   ranked.innerHTML=`<p>Reports for ${day}. A positive trend means a higher price than seven shared reports earlier.</p><div style="overflow:auto"><table><thead><tr><th>Market</th><th>₹/kg</th><th>Trend ₹/kg</th><th>Transport and fees (₹/lot)</th><th>Estimated profit</th></tr></thead><tbody>${series.map((s,i)=>`<tr><td>${s.market}</td><td>${cash(maps[i].get(day))}</td><td>${common.length>7?cash(maps[i].get(day)-maps[i].get(common.at(-8))):'—'}</td><td><input aria-label="Trip costs for ${s.market}" data-route="${i}" type="number" min="0" step="any" value="${this.routes[s.market]??0}"></td><td data-profit="${i}"></td></tr>`).join('')}</tbody></table></div><p data-best aria-live="polite"></p>`;
   const update=()=>{
    const qty=this.querySelector('[data-qty]').valueAsNumber,cost=this.querySelector('[data-cost]').valueAsNumber;
    const profits=series.map((s,i)=>{
     const route=ranked.querySelector('[data-route="'+i+'"]').valueAsNumber;
     if(route>=0)this.routes[s.market]=route;
     const net=qty>0&&cost>=0&&route>=0?qty*maps[i].get(day)-cost-route:NaN;
     ranked.querySelector('[data-profit="'+i+'"]').textContent=Number.isFinite(net)?cash(net):'—';return net;
    });
    if(qty>0)this.qty=qty;if(cost>=0)this.cost=cost;
    const best=Math.max(...profits);
    ranked.querySelector('[data-best]').textContent=Number.isFinite(best)?'Highest estimated profit on '+day+' · '+series.filter((_,i)=>Math.abs(profits[i]-best)<.005).map(s=>s.market).join(', ')+' · '+cash(best):'Enter valid costs and quantity for every market.';
   };
   this.querySelector('.yard-compare').oninput=update;update();
  }else ranked.textContent='These markets have no common reporting date.';
  const open=this.querySelector('[data-work]');if(open)open.onclick=()=>this.dispatchEvent(new CustomEvent('yard-open',{bubbles:true,detail:{market:s.market,item:s.item}}));
 }
}
customElements.define('yard-browser',YardBrowser);
