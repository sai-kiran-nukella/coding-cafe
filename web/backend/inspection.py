import io,re
import pandas as pd
from . import units

def inspect(raw,kind='seller',product=''):
 if len(raw)>16_000_000:raise ValueError('Choose a CSV under 16 MB.')
 try:f=pd.read_csv(io.BytesIO(raw),dtype=str)
 except Exception:raise ValueError('Choose a comma-separated CSV with column headers.') from None
 if f.empty:raise ValueError('The CSV has no records.')
 from .data import ALIASES
 headers={};header_unit=None
 for name in f.columns:
  key=re.sub('[^a-z0-9]','',name.lower());match=re.search(r'(?:price|rate).*?(?:per|/|\()\s*(kg|kgs|quintal|qtl|tonne|litre|liter|ltr|ml|piece|dozen|gram)\b',name,re.I)
  if match:headers[name]='price';header_unit=units.canonical(match.group(1))
  else:headers[name]=ALIASES.get(key,key)
 f=f.rename(columns=headers)
 if f.columns.duplicated().any():raise ValueError('Ambiguous price/date columns. Keep one price series.')
 def single(col):
  v=f[col].dropna().str.strip().unique() if col in f else []
  return str(v[0]) if len(v)==1 else None
 metadata={k:single(k) for k in ['city','product','market','variety','grade','basis','symbol','source']};metadata={k:v for k,v in metadata.items() if v}
 hint={'product':metadata.get('product',product),'header_unit':header_unit}
 try:unit,origin=units.detect(f,hint)
 except ValueError as e:
  if 'unit' in f:raise
  unit,origin=None,'Choose the actual price unit'
 securities=all(c in f for c in ['open','high','low','close']) or 'symbol' in f
 if kind=='seller' and securities:raise ValueError('This is a stock history. Switch to Stock research to import it.')
 required=['date','price'] if kind=='seller' else ['date','open','high','low','close']
 return {'rows':len(f),'columns':list(f.columns),'metadata':metadata,'unit':unit,'base_unit':units.base(unit) if unit else None,'unit_origin':origin,'unit_needs_confirmation':origin.startswith('Product suggestion'),'header_unit':header_unit,'missing':[c for c in required if c not in f],'preview':f.head(4).fillna('').to_dict('records'),'synthetic':bool(re.search(r'\b(synthetic|demo|test fixture)\b',raw[:20000].decode('utf-8',errors='ignore'),re.I))}
