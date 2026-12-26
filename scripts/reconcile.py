"""Private local monthly ITCR/2B CLI. No network or original-workbook writes."""
from __future__ import annotations
import collections, csv, datetime as dt, hashlib, io, json, re, sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import local_io

HEADS = ('taxable', 'igst', 'cgst', 'sgst', 'cess')
REQUIRED = ('recipient','supplier','doc_type','invoice','date','period') + HEADS
ALIASES = {
 'recipient': ['recipient','my gstin','company gstin','recipient gstin','gstin of recipient'],
 'supplier': ['supplier','vendor gstin','supplier gstin','gstin of supplier','gstin of supplier / deductor'],
 'invoice': ['invoice','invoice number','invoice no','invoice no.','document number','doc no','doc no.','note number'],
 'date': ['date','invoice date','document date','doc date','note date'],
 'period': ['period','tax period','return period','2b period','gstr-2b month'],
 'doc_type': ['doc_type','document type','doc type','invoice type','note type'],
 'taxable': ['taxable','taxable value','taxable amount'],
 'igst': ['igst','integrated tax','integrated tax amount'],
 'cgst': ['cgst','central tax','central tax amount'],
 'sgst': ['sgst','sgst/utgst','state/ut tax','state tax','state/ut tax amount'],
 'cess': ['cess','cess amount'],
 'gross': ['gross','invoice value','document value','doc value','total invoice value'],
 'id': ['id','row id'], 'section': ['section','2b section'],
 'amendment': ['amendment','is amendment'], 'split_group': ['split_group','split group'],
 'split_evidence': ['split_evidence','split evidence'], 'eligibility':['eligibility','itc eligible','itc available','itcavl'],
 'rcm':['rcm','reverse charge','reversecharge','rchrg'], 'ims_action':['ims_action','ims action','ims status'],
 'pos':['pos','place of supply','placeofsupply'],
 'history':['history','claim history'],
 'vendor_name':['vendor_name','vendor name','supplier name','party name','trade name','legal name'],
}
def plain(v):
 if isinstance(v, Decimal): return str(v)
 if isinstance(v, (dt.date,dt.datetime)): return v.isoformat()
 raise TypeError(type(v).__name__)
def norm(v): return re.sub(r'[^a-z0-9]+','',str(v).lower())
def period(v):
 if isinstance(v,(dt.date,dt.datetime)): return v.strftime('%Y-%m')
 s=str(v).strip()
 if re.fullmatch(r'\d{6}',s): s=s[2:]+'-'+s[:2] if int(s[:2])<=12 else s[:4]+'-'+s[4:]
 if re.fullmatch(r'\d{4}-\d{2}',s):
  dt.date.fromisoformat(s+'-01'); return s
 for fmt in ('%b-%y','%B %Y','%m/%Y'):
  try:return dt.datetime.strptime(s,fmt).strftime('%Y-%m')
  except ValueError:pass
 raise ValueError('Missing/invalid or ambiguous tax period: '+repr(v))
def date(v):
 if isinstance(v,(dt.date,dt.datetime)): return v.strftime('%Y-%m-%d')
 s=str(v).strip()
 for fmt in ('%Y-%m-%d','%d-%m-%Y','%d/%m/%Y'):
  try:return dt.datetime.strptime(s,fmt).strftime('%Y-%m-%d')
  except ValueError:pass
 raise ValueError('Invalid invoice date: '+repr(v))
def money(v):
 if v is None or str(v).strip()=='':return None
 if isinstance(v,bool):raise ValueError('Boolean amount is invalid')
 s=str(v).strip()
 if ',' in s:
  if not re.fullmatch(r'-?(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?',s):raise ValueError('Invalid numeric separators: '+s)
  s=s.replace(',','')
 try:d=Decimal(s)
 except InvalidOperation:raise ValueError('Invalid amount: '+repr(v))
 if not d.is_finite():raise ValueError('Non-finite amount')
 local_io.require(-6<=d.as_tuple().exponent<=12 and len(d.as_tuple().digits)<=15)
 if max(0,-d.as_tuple().exponent)>6:raise ValueError('Amount has more than six decimals; explicit mapping review required')
 if abs(d)>=Decimal('1000000000000'):raise ValueError('Amount exceeds supported exact Excel review range')
 return d
def text(v,name):
 if not isinstance(v,str) or not v.strip(): raise ValueError(name+' must be nonempty text; numeric identifiers are not accepted')
 return v.strip()
def mapping(headers, explicit=None):
 nonblank=[str(x).strip() for x in headers if x is not None and str(x).strip()]
 if len(nonblank)!=len(set(nonblank)):raise ValueError('Duplicate source column headers')
 out={}
 for key, names in ALIASES.items():
  if explicit and key in explicit:
   found=[j for j,h in enumerate(headers) if str(h)==explicit[key]]
  else:found=[j for j,h in enumerate(headers) if norm(h) in {norm(n) for n in names}]
  if len(found)>1:raise ValueError('Ambiguous column mapping for '+key)
  if found:out[key]=found[0]
 return out
def canonical(raw, cols, meta, locator, rid):
 r={k:raw[j] for k,j in cols.items()}
 local_io.require(all(not isinstance(v,(list,dict)) and len(str(v))<=2048 for v in r.values()))
 for k in ('recipient','period'):
  if k not in r and k in meta:r[k]=meta[k]
 missing=[k for k in REQUIRED if k not in r and not (k=='period' and meta.get('_extract_only'))]
 if missing:raise ValueError('Missing required columns: '+','.join(missing))
 for k in ('recipient','supplier','invoice','doc_type'):r[k]=text(r[k],k)
 r['recipient']=r['recipient'].upper();r['supplier']=r['supplier'].upper()
 for k in ('recipient','supplier'):
  if not re.fullmatch(r'[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]',r[k]):raise ValueError('Invalid GSTIN shape at '+locator+': '+k)
 from engine import gstin_valid
 if not all(gstin_valid(r[k]) for k in ('recipient','supplier')):raise ValueError('Invalid GSTIN state/checksum at '+locator)
 typ=norm(r['doc_type']);types={'invoice':'INVOICE','inv':'INVOICE','invoices':'INVOICE','creditnote':'CREDIT_NOTE','credit':'CREDIT_NOTE','c':'CREDIT_NOTE','debitnote':'DEBIT_NOTE','debit':'DEBIT_NOTE','d':'DEBIT_NOTE'}
 if typ not in types:raise ValueError('Unsupported document type '+repr(r['doc_type'])+'; map explicitly')
 r['doc_type']=types[typ];r['date']=date(r['date'])
 supplied=r.get('period')
 r['period']=None if meta.get('_extract_only') and supplied in (None,'') else period(supplied)
 for k in HEADS+('gross',):
  if k in r:r[k]=money(r[k])
 if meta.get('period') and r['period']!=period(meta['period']):raise ValueError('Row period conflicts with input metadata at '+locator)
 if meta.get('recipient') and r['recipient']!=str(meta['recipient']).upper():raise ValueError('Row GSTIN conflicts with input metadata')
 if 'amendment' in r:
  if isinstance(r['amendment'],str):
   if norm(r['amendment']) not in ('true','false','y','n','yes','no','1','0',''):raise ValueError('Ambiguous amendment flag')
   r['amendment']=norm(r['amendment']) in ('true','y','yes','1')
 if 'rcm' in r and r['rcm'] not in (None,''):
  flag=norm(r['rcm'])
  if flag not in ('y','n','yes','no','true','false','1','0'):raise ValueError('Unknown/blank reverse charge flag at '+locator)
  if flag in ('y','yes','true','1'):
   if str(r.get('section','normal')).upper() not in ('NORMAL','B2B','CDNR','RCM','NONE',''):raise ValueError('Conflicting RCM and section flags')
   r['section']='RCM'
  elif str(r.get('section','normal')).upper()=='RCM':raise ValueError('Reverse charge flag conflicts with RCM section')
 if 'eligibility' in r and norm(r['eligibility']) in ('n','no','ineligible','blocked'):r['eligibility']='no'
 if 'ims_action' in r and r['ims_action'] not in (None,''):
  ims=norm(r['ims_action'])
  if ims in ('r','rejected','reject','p','pending'):r['section']='IMS_REVIEW'
  elif ims not in ('a','accepted','accept','noaction','na'):raise ValueError('Unsupported IMS action at '+locator)
 if r.get('pos') is not None:r['pos']=str(r['pos']).strip()

 r['id']=str(r.get('id') or rid);r['locator']=locator
 r['normalized_invoice']=re.sub(r'[^A-Z0-9]','',r['invoice'].upper())
 return r

def portal_rows(obj):
 """Explicit narrow GSTN b2b/cdnr adapter; unsupported sections fail closed."""
 data=obj.get('data',obj)
 if not isinstance(data,dict) or not any(k in data for k in ('b2b','cdnr','docdata')):return None
 root=data.get('docdata',data)
 if not isinstance(root,dict):raise ValueError('Unsupported docdata type')
 sections=set(root)-{'b2b','cdnr','gstin','rtnprd','fp','version','gen_dt'}
 if any(root[k] not in (None,[],{},'') for k in sections):raise ValueError('Unsupported nonempty 2B sections: '+','.join(sorted(sections)))
 recipient=obj.get('gstin',data.get('gstin')); per=obj.get('rtnprd',obj.get('fp',data.get('rtnprd',data.get('fp'))))
 rows=[]
 for section,key in [('b2b','inv'),('cdnr','nt')]:
  for vi,vendor in enumerate(root.get(section,[])):
   for di,doc in enumerate(vendor.get(key,[])):
    items=doc.get('itms') or [doc]
    for n,item in enumerate(items):
     tax=item.get('itm_det',item)
     r={'recipient':recipient,'supplier':vendor.get('ctin'),'period':per,'invoice':doc.get('inum',doc.get('nt_num')),'date':doc.get('idt',doc.get('nt_dt')),'doc_type':'Invoice' if section=='b2b' else {'C':'Credit Note','D':'Debit Note'}.get(doc.get('ntty'),'Unknown'), 'section':section}
     if 'rchrg' in doc:r['rcm']=doc['rchrg']
     if 'itcavl' in doc:r['eligibility']=doc['itcavl']
     for imskey in ('ims_action','imsact','ims'):
      if imskey in doc:r['ims_action']=doc[imskey]
     if 'pos' in doc:r['pos']=doc['pos']
     if vendor.get('trdnm') or vendor.get('lgnm'):r['vendor_name']=vendor.get('trdnm') or vendor.get('lgnm')
     for field,source in [('taxable','txval'),('igst','igst'),('cgst','cgst'),('sgst','sgst'),('cess','cess')]:r[field]=tax.get(source)
     # Never invent signs from note types. Source note amounts may be positive magnitudes;
     # they require explicit documented sign mapping outside this supported adapter.
     if section=='cdnr' and doc.get('ntty')=='C' and any(money(r[h]) is not None and money(r[h])>0 for h in HEADS):raise ValueError('Unsigned positive credit-note amounts require explicit sign conversion evidence')
     r['id']='T'+str(len(rows)+1);r['split_group']=section+':'+str(len(rows)) if len(items)>1 else ''
     if len(items)>1:r['split_group']=f'{section}/{vi}/{key}/{di}';r['split_evidence']='GSTN itms rate lines under one source document'
     r['_portal_locator']=f'{section}/{vi}/{key}/{di}/itms/{n}'
     rows.append(r)
 return {'role':'two_b','period':per,'rows':rows}

def unique(items):
 result=dict(items)
 local_io.require(len(result)==len(items))
 return result

def load_input(path, role, cfg=None):
 data=local_io.snapshot(path);path=Path(path);cfg=cfg or {};digest=hashlib.sha256(data).hexdigest();ext=path.suffix.lower();meta={};tables=[]
 if ext=='.json':
  obj=json.loads(data.decode(encoding='utf-8-sig'),parse_float=Decimal,object_pairs_hook=unique)
  if isinstance(obj,dict):
   adapted=portal_rows(obj)
   if adapted is not None:obj=adapted
   meta={k:v for k,v in obj.items() if k!='rows'};rows=obj.get('rows')
  else:rows=obj
  if not isinstance(rows,list) or not rows or any(not isinstance(x,dict) for x in rows):raise ValueError('JSON requires a nonempty rows array')
  headers=list(dict.fromkeys(k for r in rows for k in r));local_io.require(len(headers)<=256 and len(headers)*len(rows)<=max(300000,32*local_io.ROWS));tables=[('JSON',1,headers,[[r.get(h) for h in headers] for r in rows])]
 elif ext in ('.csv','.tsv'):
  with io.StringIO(data.decode('utf-8-sig'),newline='') as f:
   reader=csv.reader(f,delimiter='\t' if ext=='.tsv' else ',');matrix=[]
   for row in reader:
    local_io.require(len(row)<=256 and len(matrix)<=local_io.ROWS)
    matrix.append(row)
  if not matrix:raise ValueError('Empty input')
  tables=[('CSV',1,matrix[0],matrix[1:])]
 elif ext=='.xlsx':
  import openpyxl
  wb=local_io.workbook(data,streaming=True)
  for sheet in wb:
   if cfg.get('sheet') and sheet.title!=cfg['sheet']:continue
   sheet.reset_dimensions()
   matrix=[]
   width=0
   for cells in sheet.iter_rows():
    local_io.require(all(c.data_type!='f' and len(str(c.value))<=2048 for c in cells))
    width=max(width,len(cells))
    matrix.append([c.value for c in cells])
   for row in matrix:row.extend([None]*(width-len(row)))
   for n,header in enumerate(matrix[:30],1):
    aliases={norm(h) for h in header if h is not None and str(h).strip()}
    explicit=cfg.get('columns',{})
    plausible={k for k in REQUIRED if aliases.intersection({norm(explicit[k])} if k in explicit else {norm(a) for a in ALIASES[k]})}
    structural=set(REQUIRED)-({'period'} if cfg.get('extract_only') else set())
    if len(structural&plausible)<len(structural)-2:
     continue
    cols=mapping(header,explicit)
    if len(structural&set(cols))>=len(structural)-2:
     tables.append((sheet.title,n,list(header),matrix[n:]));break
  wb.close()
  if len(tables)!=1:raise ValueError('XLSX needs one unambiguous data sheet/header; specify sheet/columns mapping')
 else:raise ValueError('Supported input types: .csv .tsv .xlsx .json')
 if meta.get('role') and meta['role']!=role:raise ValueError('Input role does not match '+role)
 if meta.get('version') not in (None,'1',1):raise ValueError('Unsupported canonical schema version')
 name,header_row,headers,rawrows=tables[0];cols=mapping(headers,cfg.get('columns'));meta['_headers']=headers
 meta['_extract_only']=bool(cfg.get('extract_only'))
 if any(k in meta for k in ('snapshots','snapshot_versions','exports')):raise ValueError('Multiple snapshots or exports must be selected explicitly; no automatic merge')
 rows=[]
 for n,raw in enumerate(rawrows,header_row+1):
  if not any(v is not None and str(v).strip() for v in raw):continue
  if len(raw)!=len(headers):raise ValueError('Row width differs from header at '+str(n))
  rows.append(canonical(raw,cols,meta,f'{role}!{name}!row {n}',('B' if role=='books' else 'T')+str(len(rows)+1)))
 local_io.require(len(rows)<=local_io.ROWS and len({r['recipient'] for r in rows})<=100)
 if not rows:raise ValueError('No document records found')
 if len({r['id'] for r in rows})!=len(rows):raise ValueError('Duplicate source row IDs')
 periods={r['period'] for r in rows}
 if len(periods)!=1 and not meta['_extract_only']:raise ValueError('Mixed periods need explicit current/history scope; refusing ambiguous monthly population')
 one_period=next(iter(periods)) if len(periods)==1 else None
 return rows,{'sha256':digest,'role':role,'period':one_period,'recipients':sorted({r['recipient'] for r in rows}),'rows':len(rows),'mapping':{k:str(headers[j]) for k,j in cols.items()},'sheet':name,'header_row':header_row}

def verify_accounting(books,two_b,result):
 records=result['records'];sides={'books':books,'two_b':two_b}; controls={}
 for side,rows in sides.items():
  seen=collections.Counter(x for rec in records for x in rec.get(side,[]))
  if seen!=collections.Counter(r['id'] for r in rows):raise ValueError('Unaccounted/reused source rows on '+side)
  totals={h:sum((r[h] for r in rows if r[h] is not None),Decimal(0)) for h in HEADS}
  missing={h:sum(r[h] is None for r in rows) for h in HEADS}
  byid={r['id']:r for r in rows}
  output_totals={h:sum((byid[i][h] for rec in records for i in rec.get(side,[]) if byid[i][h] is not None),Decimal(0)) for h in HEADS}
  if totals!=output_totals:raise ValueError('Input/output money conservation failed')
  controls[side]={'count':len(rows),'totals':totals,'missing':missing,'unaccounted':{h:totals[h]-output_totals[h] for h in HEADS}}
 return controls

def excel_num(v):
 if v is None:return None
 # Excel numeric cells use 15-digit arithmetic.
 return float(v)
def literal(v):
 if v is None:return None
 s=str(v)
 return s
def portable_report(path,sheets):
 # In-memory writes with cached results constructed from the exact Decimal ledger.
 # Formula caches are independently verified; native Excel recalculation is a separate test.
 import xlsxwriter

 wb=xlsxwriter.Workbook(path,{'in_memory':True,'strings_to_formulas':False,'strings_to_urls':False})
 try:
  wb.set_calc_mode('auto')
  base={'font_name':'Helvetica Neue','font_size':10,'valign':'vcenter'}
  normal=wb.add_format(base)
  title=wb.add_format({**base,'font_size':14,'bold':True,'font_color':'#233B50'})
  muted=wb.add_format({**base,'italic':True,'font_color':'#3A647D'})
  head=wb.add_format({**base,'bold':True,'bg_color':'#E9F1F6','font_color':'#233B50','text_wrap':True})
  moneyfmt=wb.add_format({**base,'num_format':'#,##0.00;(#,##0.00);0.00'})
  day=wb.add_format({**base,'num_format':'dd-mmm-yyyy'})
  month=wb.add_format({**base,'num_format':'mmm-yyyy'})
  for spec in sheets:
   sh=wb.add_worksheet(spec['name'])
   sh.hide_gridlines(2)
   sh.freeze_panes(5,8 if spec['name']=='Review' else 5 if spec.get('working') else 0)
   sh.set_column(0,0,2)
   sh.set_column(1,len(spec['headers']),18)
   for col,width in spec.get('widths',{}).items():sh.set_column(col+':'+col,width)
   if spec['name']=='Review':sh.set_column(24,25,28)
   if spec['name']=='Review':
    sh.set_column(2,2,23);sh.set_column(3,3,23);sh.set_column(5,5,56)
   sh.write_string(1,1,spec['title'],title)
   sh.write_string(2,1,spec.get('subtitle',spec['name']),muted)
   sh.set_row(4,27)
   for j,val in enumerate(spec['headers'],1):
    fmt=head
    if spec.get('working'):
     color='#F8CBAD' if j in (11,12,13,14,*range(26,33)) else '#BDD7EE' if 33<=j<=38 else '#17365D'
     fmt=wb.add_format({**base,'bold':True,'bg_color':color,'font_color':'#FFFFFF' if color=='#17365D' else '#17365D','text_wrap':True})
    sh.write_string(4,j,val,fmt)
   num=set(spec.get('numeric',[]));cache=spec.get('cache')
   for r,row in enumerate(spec['rows'],5):
    for j,val in enumerate(row,1):
     if val is None:continue
     fmt=moneyfmt if j in num else normal
     if spec.get('working'):
      if j in (5,12):fmt=day
      if j in (6,27):fmt=month
     if cache is not None and j in cache[r-5] and isinstance(val,str) and val.startswith('='):
      local_io.require(len(val)<=8192)
      sh.write_formula(r,j,val,fmt,cache[r-5][j])
     elif isinstance(val,str):
      if len(val)>32767:raise ValueError('Text exceeds safe Excel cell length; preserve source and narrow the export')
      sh.write_string(r,j,val,fmt)
     else:sh.write(r,j,val,fmt)
   if spec.get('working'):
    from xlsxwriter.utility import xl_col_to_name
    for j in (13,14,15,*range(19,26),*range(28,39)):
     col=xl_col_to_name(j)
     values=[cache[k].get(j,row[j-1]) for k,row in enumerate(spec['rows'])]
     total=sum(v for v in values if isinstance(v,(int,float)))
     sh.write_formula(3,j,f'=SUBTOTAL(9,{col}6:{col}{len(values)+5})',moneyfmt,total)
   if spec['rows']:sh.autofilter(4,1,len(spec['rows'])+4,len(spec['headers']))
 finally:wb.close()
def report(path, books, two_b, result, metadata, controls):
 rows_by_side={'books':books,'two_b':two_b};ids={s:{r['id']:i+6 for i,r in enumerate(rows)} for s,rows in rows_by_side.items()}
 fields=['id','recipient','supplier','doc_type','invoice','date','period',*HEADS,'locator','normalized_invoice','section','eligibility','history','pos','match_status','vendor_name']
 assigned={s:{rid:rec['status'] for rec in result['records'] for rid in rec.get(s,[])} for s in rows_by_side}
 sheets=[]
 for side,name in [('books','Books'),('two_b','2B')]:
  rows=[]
  for r in rows_by_side[side]:rows.append([excel_num(r.get(f)) if f in HEADS else literal(assigned[side][r['id']]) if f=='match_status' else literal(r.get(f)) for f in fields])
  sheets.append({'name':name,'title':name+' source records','headers':fields,'rows':rows,'numeric':list(range(8,13))})
 review=[];review_cache=[]
 for i,rec in enumerate(result['records'],6):
  links={s:[ids[s][rid] for rid in rec.get(s,[])] for s in ids}
  gstins=sorted({rows_by_side[s][n-6]['recipient'] for s,nums in links.items() for n in nums})
  row=[str(i-5),','.join(gstins),rec['status'],rec.get('method',''),rec.get('reason',''),', '.join(rec.get('books',[])),', '.join(rec.get('two_b',[]))]
  for side,name in [('books','Books'),('two_b','2B')]:
   for h in HEADS:
    c=chr(ord('B')+fields.index(h));refs=[f"'{name}'!{c}{n}" for n in links[side]]
    row.append('=IF(COUNT('+','.join(refs)+')<'+str(len(refs))+',"",SUM('+','.join(refs)+'))' if refs else 0)
  for h in range(5):row.append(f'=IF(OR({chr(73+h)}{i}="",{chr(78+h)}{i}=""),"",{chr(73+h)}{i}-{chr(78+h)}{i})')
  for side,name in [('books','Books'),('two_b','2B')]:
   refs=[f"'{name}'!B{n}" for n in links[side]]
   row.append('=COUNTA('+','.join(refs)+')' if refs else 0)
  caches={}; vals=[]
  for side in ('books','two_b'):
   for h in HEADS:
    pieces=[rows_by_side[side][q-6][h] for q in links[side]]
    vals.append(None if any(x is None for x in pieces) else sum(pieces,Decimal(0)))
  for k,v in enumerate(vals,8):caches[k]=excel_num(v) if v is not None else ''
  for k in range(5):
   a,b=vals[k],vals[k+5]
   caches[18+k]=excel_num(a-b) if a is not None and b is not None else ''
  caches[23]=len(links['books']);caches[24]=len(links['two_b'])
  review_cache.append(caches)
  row.extend([literal(' / '.join(sorted({str(rows_by_side[side][pos-6].get('vendor_name') or '').strip() for pos in links[side]}-{''}))) or None for side in ('books','two_b')])
  row.append(rec.get('candidate_count',0))
  review.append(row)
 headers=['Group','Recipient GSTIN','Status','Method','Reason','Book IDs','2B IDs']+['Books '+h for h in HEADS]+['2B '+h for h in HEADS]+['Difference '+h for h in HEADS]+['Book row count','2B row count','Books vendor','2B vendor','Review candidate count']
 sheets.insert(0,{'name':'Review','title':'Monthly ITCR versus GSTR-2B review','headers':headers,'rows':review,'numeric':list(range(8,23)),'cache':review_cache,'subtitle':result['headline']})
 controlrows=[]; control_cache=[]
 source_groups=collections.defaultdict(lambda:[Decimal(0)]*6)
 for side,rows in rows_by_side.items():
  for r in rows:
   subtotal=source_groups[side,r['recipient'],assigned[side][r['id']]]
   subtotal[5]+=1
   for h,i in zip(HEADS,range(5)):
    if r[h] is not None:subtotal[i]+=r[h]
 for side,name,startcol in [('books','Books',9),('two_b','2B',14)]:
  for recipient in sorted({r['recipient'] for r in rows_by_side[side]}):
   for status in sorted({r['status'] for r in result['records']}):
    values=source_groups.get((side,recipient,status),[Decimal(0)]*6)
    for k,h in enumerate(HEADS+('rows',)):
     expected=values[k]
     # Independent source sum and Review status/recipient aggregate.
     sourcecol='B' if h=='rows' else chr(ord('B')+fields.index(h));rc=('X' if side=='books' else 'Y') if h=='rows' else chr(64+startcol+k);n=len(review)+5
     rr=len(controlrows)+6
     source_last=max(6,len(rows_by_side[side])+5);statuscol=chr(ord('B')+fields.index('match_status'))
     source=f'=SUMIFS(\'{name}\'!{sourcecol}6:{sourcecol}{source_last},\'{name}\'!C6:C{source_last},C{rr},\'{name}\'!{statuscol}6:{statuscol}{source_last},D{rr})'
     if h=='rows':source=f'=COUNTIFS(\'{name}\'!C6:C{source_last},C{rr},\'{name}\'!{statuscol}6:{statuscol}{source_last},D{rr})'
     control_cache.append({6:excel_num(expected),7:excel_num(expected),8:0,9:0})
     controlrows.append([side,recipient,status,h,excel_num(expected),source,f'=SUMIFS(Review!{rc}6:{rc}{max(6,n)},Review!C6:C{max(6,n)},C{rr},Review!D6:D{max(6,n)},D{rr})',f'=G{rr}-F{rr}',f'=H{rr}-F{rr}'])
 sheets.append({'name':'Controls','title':'Independent source and status tie-outs','headers':['Side','Recipient GSTIN','Status','Tax head','Independent Decimal input','Source formula','Review formula','Source residual','Review residual'],'rows':controlrows,'numeric':[5,6,7,8,9],'cache':control_cache})
 maprows=[[side,k,literal(json.dumps(v,default=plain,ensure_ascii=False))] for side,meta in metadata.items() for k,v in meta.items()]
 sheets.append({'name':'Mapping','title':'Input mapping and source hashes','headers':['Side','Field','Value'],'rows':maprows,'numeric':[]})
 portable_report(path,sheets)
 verify_saved_report(path,books,two_b)

def verify_saved_report(path,books,two_b):
 # Reopen exact saved workbook, verify row values and required formulas.
 import openpyxl
 wb=openpyxl.load_workbook(path,read_only=True,data_only=False)
 for name,source in [('Books',books),('2B',two_b)]:
  from itertools import zip_longest
  for row,r in zip_longest(wb[name].iter_rows(min_row=6,values_only=True),source):
   if row is None or r is None:raise ValueError('Saved workbook row count differs')
   if row[1]!=r['id'] or row[5]!=r['invoice'] or row[2]!=r['recipient']:raise ValueError('Saved identifiers differ')
   for j,h in enumerate(HEADS,8):
    if row[j] is None and r[h] is None:continue
    if row[j] is None or abs(Decimal(str(row[j]))-r[h])>Decimal('0.000001'):raise ValueError('Saved amount differs')
 for row in wb['Controls'].iter_rows(min_row=6,values_only=True):
  if not all(isinstance(row[j],str) and row[j].startswith('=') for j in (6,7,8,9)):raise ValueError('Saved control formulas missing')
 wb.close()
 wb=openpyxl.load_workbook(path,read_only=True,data_only=True)
 for row in wb['Controls'].iter_rows(min_row=6,values_only=True):
  if any(not isinstance(row[j],(int,float)) for j in (5,6,7,8,9)):raise ValueError('Control formulas lack numeric recalculated results')
  if any(abs(Decimal(str(row[j]))-Decimal(str(row[5])))>Decimal('0.000001') for j in (6,7)):raise ValueError('Recalculated control differs from independent Decimal input')
  if any(abs(Decimal(str(row[j])))>Decimal('0.000001') for j in (8,9)):raise ValueError('Recalculated control residual is nonzero')
 wb.close()

def main(argv=None):
 ap=local_io.Parser(description=__doc__)
 ap.add_argument('--books',required=True,action='append')
 ap.add_argument('--two-b',required=True,action='append')
 ap.add_argument('--output','--out',required=True);ap.add_argument('--mapping')
 ap.add_argument('--audit-layout',action='store_true',help='Use the legacy technical audit workbook instead of the numbered two-way working.')
 ap.add_argument('--extract-only',action='store_true',help='Diagnostic only. If scope is unverified, inventory rows without asserting matches.')
 ap.add_argument('--tolerance',type=Decimal,default=Decimal('5'),help='Positive INR tolerance per head/value and total tax; default 5.')
 local_io.limits(ap)
 ap.add_argument("--large-layout",action="store_true")
 a=ap.parse_args(argv)
 local_io.configure(a)
 if len(a.books)!=1 or len(a.two_b)!=1:raise ValueError('Choose one source and one 2B snapshot; repeated input arguments are not merged')
 out=io.BytesIO()
 sources=[]
 cfg={}
 if a.mapping:
  raw=local_io.snapshot(a.mapping)
  sources.append((a.mapping,local_io.digest(raw)))
  cfg=json.loads(raw,object_pairs_hook=unique)
 local_io.require(a.tolerance.is_finite() and 0<a.tolerance<=1000000)
 b,bmeta=load_input(a.books[0],'books',{**(cfg.get('books') or {}),'extract_only':a.extract_only})
 t,tmeta=load_input(a.two_b[0],'two_b',{**(cfg.get('two_b') or {}),'extract_only':a.extract_only})
 if bmeta['sha256']==tmeta['sha256']:raise ValueError('Same file/data supplied for both roles')
 declared=bool(bmeta['period'] and bmeta['period']==tmeta['period'])
 if not declared and not a.extract_only:raise ValueError('Input tax periods differ or missing; explicit scope needed')
 same=bmeta['recipients']==tmeta['recipients']
 if not same and not a.extract_only:raise ValueError('Recipient GSTIN coverage differs between inputs')
 from engine import reconcile
 common=set(bmeta['recipients']).intersection(tmeta['recipients'])
 def compare_info(side, rows, relevant):
  selected=[r for r in rows if relevant(r)]
  return {'rows':len(selected),**{h:sum((r[h] for r in selected if r[h] is not None),Decimal(0)) for h in HEADS}}
 if not declared:
  result={'records':[{'books':[r['id']] if side=='books' else [],'two_b':[r['id']] if side=='two_b' else [],
             'status':'Scope unverified','method':'extract only','reason':'No verified comparable return period; no document link asserted'}
             for side,rs in [('books',b),('two_b',t)] for r in rs]}
 else:
  result=reconcile([r for r in b if r['recipient'] in common],[r for r in t if r['recipient'] in common],tolerance=a.tolerance)
  if not same:
   for side,rs in [('books',b),('two_b',t)]:
    for r in rs:
     if r['recipient'] not in common:
      result['records'].append({'books':[r['id']] if side=='books' else [],'two_b':[r['id']] if side=='two_b' else [],
                         'status':'Scope only','method':'recipient coverage','reason':'Recipient GSTIN absent from other supplied extract; no pair'})
 statuses=dict(collections.Counter(r['status'] for r in result['records']))
 if not declared:scope_status='Extract comparison only: return period not verified'
 elif not same:scope_status=f"Extract diagnostic for {bmeta['period']}: one-sided GSTINs separated"
 elif a.extract_only:scope_status=f"Extract comparison for declared period {bmeta['period']}"
 else:scope_status=f"Declared return period {bmeta['period']}; snapshot completeness not independently verified"
 result['headline']=f"Confirmed matches: {statuses.get('Matched',0)}. {scope_status}."
 cohorts={k:{side:compare_info(side,rs,fn) for side,rs in [('books',b),('two_b',t)]} for k,fn in [
    ('common_GSTINs',lambda r:r['recipient'] in common),('one_sided_GSTINs',lambda r:r['recipient'] not in common)]} if declared else {}
 controls=verify_accounting(b,t,result)
 for src,meta in [(a.books[0],bmeta),(a.two_b[0],tmeta)]:
  sources.append((src,bytes.fromhex(meta['sha256'])))
 if a.large_layout or max(len(b),len(t))>10000:
  from large_report import report as large_report
  large_report(out,b,t,result,controls)
 elif a.audit_layout:
  report(out,b,t,result,{'books':bmeta,'two_b':tmeta},controls)
 else:
  from numbered_reco import compare_groups,cached_specs,verify
  views,_=compare_groups(b,t,result)
  specs=cached_specs(views,a.tolerance)
  if a.extract_only:
   for spec in specs[:2]:spec['subtitle']=scope_status
  portable_report(out,specs)
  verify(out,views)
 local_io.publish(a.output,out,sources)
 return 0

if __name__=='__main__':
 try:
  sys.exit(main())
 except Exception:
  sys.exit('Blocked. Check local paths, input format, scope and limits.')
