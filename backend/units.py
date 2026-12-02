"""Explicit dimensional units; product suggestions never override source units."""
import re
UNITS={'kg':('kg',1),'gram':('kg',.001),'quintal':('kg',100),'tonne':('kg',1000),'litre':('litre',1),'ml':('litre',.001),'piece':('piece',1),'dozen':('piece',12)}
ALIASES={'kgs':'kg','kilogram':'kg','kilograms':'kg','g':'gram','grams':'gram','qtl':'quintal','quintals':'quintal','qt':'quintal','tonnes':'tonne','ton':'tonne','litres':'litre','liter':'litre','liters':'litre','ltr':'litre','l':'litre','millilitre':'ml','millilitres':'ml','pcs':'piece','pieces':'piece','unit':'piece','units':'piece','each':'piece','nos':'piece','number':'piece','dozens':'dozen','dz':'dozen'}
PRODUCTS=[{'name':n,'unit':u,'category':c,'icon':i} for n,u,c,i in [('Tomato','kg','Vegetables','tomato'),('Onion','kg','Vegetables','onion'),('Potato','kg','Vegetables','potato'),('Rice','kg','Grains','grain'),('Wheat','kg','Grains','grain'),('Milk','litre','Dairy','milk'),('Eggs','dozen','Poultry','eggs')]]
def canonical(value):
 s=str(value).strip().lower();s=re.sub(r'^(₹|rs\.?|inr)\s*(per|/)?\s*','',s);s=re.sub(r'^per\s+','',s);s=ALIASES.get(s,s)
 if s not in UNITS:raise ValueError('Use kg, gram, quintal, tonne, litre, ml, piece or dozen. The unit must describe the actual source price.')
 return s

def base(value):return UNITS[canonical(value)][0]
def factor(value):return UNITS[canonical(value)][1]
def options(base_unit):return [k for k,(b,_) in UNITS.items() if b==base_unit]
def product_hint(product):
 return next((p['unit'] for p in PRODUCTS if p['name'].casefold()==str(product).strip().casefold()),None)

def detect(frame,meta):
 """CSV unit column > explicit price header > declaration > confirmed product suggestion."""
 if 'unit' in frame:
  values=frame.unit.dropna().map(canonical).unique()
  if len(values)!=1 or frame.unit.isna().any():raise ValueError('Use one explicit unit for every row; mixed or missing units need correction.')
  if meta.get('header_unit') and canonical(meta['header_unit'])!=values[0]:raise ValueError('Price-header and unit-column declarations disagree. Correct the file before importing.')
  return str(values[0]),'CSV unit column'
 header=meta.get('header_unit')
 if header:return canonical(header),'Price column header'
 if meta.get('unit') and meta['unit']!='auto':return canonical(meta['unit']),'Confirmed import setting'
 hint=product_hint(meta.get('product',''))
 if hint:return hint,'Product suggestion (confirm before importing)'
 raise ValueError('The file does not specify a price unit. Choose the unit explicitly.')
