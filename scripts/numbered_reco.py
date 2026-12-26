"""Two-way working papers. Display associations never change engine allocations."""
from collections import defaultdict, Counter
from datetime import date
from decimal import Decimal as D
from itertools import zip_longest
import re
from engine import HEADS, normalize_invoice

SIDES = ('books','two_b')
NAMES = ('ITC Register','GSTR-2B')
WIDE = D(100)
REASONS = {
    'E_BLANK_AMOUNT':'Missing amount', 'E_PRIMARY_INVALID':'Incomplete opposite invoice',
    'E_SIGN':'Document sign differs', 'E_SPLIT':'Inconsistent split lines',
    'E_AMENDMENT':'Amendment', 'E_HISTORY':'Claim history', 'E_PRIOR_FY':'Earlier FY',
    'E_ELIGIBILITY':'Eligibility flag', 'E_FUTURE_DATE':'Future invoice date',
    'E_POS':'Place of supply missing', 'E_POS_HEAD':'Place of supply and tax head differ',
    'E_SECTION_UNSUPPORTED':'Separate section', 'E_SECTION':'Separate section',
    'E_DUPLICATE':'Repeated invoice number', 'E_MULTI_MATCH':'Multiple matches',
    'E_LOOKALIKE':'Leading zero or O/0 differs', 'E_ZERO_ALTERNATE':'Zero values',
}
def similar(a,b):
    a,b = map(normalize_invoice,(a,b))
    if not a or not b: return False
    if a==b: return True
    if min(len(a),len(b))<5 or abs(len(a)-len(b))>1: return False
    if len(a)>len(b): a,b=b,a
    i=next((i for i,(x,y) in enumerate(zip(a,b)) if x!=y),len(a))
    if len(a)<len(b): return a[i:]==b[i+1:]
    return a[i+1:]==b[i+1:] or (a[i:i+2]==b[i:i+2][::-1] and a[i+2:]==b[i+2:])

def doc(rows):
    d=dict(rows[0])
    if len(rows)>1:
        for h in (*HEADS,'gross'):
            d[h]=sum(r[h] for r in rows) if all(r.get(h) is not None for r in rows) else None
    d['lines']=rows
    return d

def gap(a,b):
    v=[a[h]-b[h] for h in HEADS]
    diffs=v+[sum(v[1:])]
    if a.get('gross') is not None and b.get('gross') is not None:
        diffs.append(a['gross']-b['gross'])
    return max(map(abs,diffs))

def same_heads(a,b):
    return all(bool(a[h])==bool(b[h]) for h in HEADS[1:])

def wider(a,b):
    if not any(a[h] for h in HEADS) or not any(b[h] for h in HEADS): return False
    if not same_heads(a,b): return False
    if a['supplier']!=b['supplier']:
        return a['invoice']==b['invoice'] and a['date']==b['date'] and gap(a,b)==0
    return a['invoice']!=b['invoice'] and gap(a,b)<=WIDE

def compare_groups(books,two_b,result):
    """Index only unused documents. Block ties on either end, including dense buckets."""
    pos=[{r['id']:i for i,r in enumerate(rows)} for rows in (books,two_b)]
    groups=[]; pool=[[],[]]
    for rec in result['records']:
        pair=[doc([rows[pos[j][i]] for i in rec[s]]) if rec[s] else None
              for j,(s,rows) in enumerate(zip(SIDES,(books,two_b)))]
        status=rec['status']
        why=rec['reason'].split(':',1)[0]
        if all(pair):
            groups.append((pair,REASONS.get(why,''),status))
        elif status in ('Only in ITCR','Only in 2B'):
            j=int(pair[0] is None)
            pool[j].append(pair[j])
        else:
            note=REASONS.get(why,status.replace(' review',''))
            if why.startswith('E_SECTION'):
                section=(pair[0] or pair[1]).get('section')
                note='IMS status' if section=='IMS_REVIEW' else status.split(' ')[0] if status!='Needs review' else 'Separate section'
            if why=='E_BLANK_AMOUNT': note+=' – '+', '.join(h.upper() for h in HEADS if (pair[0] or pair[1])[h] is None)
            groups.append((pair,note,status))
    def keys(a):
        fy=int(a['date'][:4])-(int(a['date'][5:7])<4)
        base=(a['recipient'],a['doc_type'],fy)
        yield (*base,'invoice',a['invoice'],a['date'])
        yield (*base,'amount',a['supplier'],int(a['taxable']//WIDE))
    index=defaultdict(list)
    for j,t in enumerate(pool[1]):
        for k in keys(t): index[k].append(j)
    left=Counter();right=Counter();choice={};blocked=set()
    for i,b in enumerate(pool[0]):
        k1,k2=keys(b)
        for key in [k1]+[(*k2[:-1],k2[-1]+v) for v in (-1,0,1)]:
            values=index.get(key,())
            if len(values)>500:
                blocked.add(key);left[i]+=2
                continue
            for j in values:
                if wider(b,pool[1][j]):
                    left[i]+=1;right[j]+=1;choice[i]=j
    for key in blocked:
        for j in index[key]:right[j]+=2
    used=set()
    for i,b in enumerate(pool[0]):
        if left[i]==1 and right[choice[i]]==1:
            j=choice[i];used.add(j)
            groups.append(([b,pool[1][j]],'','Comparison only'))
        else:groups.append(([b,None],'Multiple matches' if left[i] else '','Only in ITCR'))
    for j,t in enumerate(pool[1]):
        if j not in used:groups.append(([None,t],'Multiple matches' if right[j] else '','Only in 2B'))
    views=[[],[]]; ledger=[]
    for number,(pair,note,status) in enumerate(groups,1):
        if all(pair):
            a,b=pair
            if a['recipient']!=b['recipient'] or a['doc_type']!=b['doc_type']:raise ValueError('Invalid comparison scope')
            if not note and a['invoice']!=b['invoice'] and similar(a['invoice'],b['invoice']):note='Similar number'
        entry={'pair':number if all(pair) else None,'basis':status,'fact':note}
        for j,d in enumerate(pair):
            entry[SIDES[j]]=[x['id'] for x in d['lines']] if d else []
            if d: views[j].append((d,pair[1-j],entry))
        ledger.append(entry)
    for j,rows in enumerate(views):
        rows.sort(key=lambda row:pos[j][row[0]['id']])
        if Counter(i for d,_,e in rows for i in e[SIDES[j]])!=Counter(pos[j].keys()):raise ValueError('Source allocation changed')
    return views,ledger

def labels(peer):
    return [
        f'Matched with {peer} – invoice no',
        f'Almost matched with {peer} – invoice no, value differs',
        f'Invoice no agrees with {peer}, vendor GSTIN differs',
        f'Matched with {peer} – amount & date tie, invoice no differs',
        f'{peer} – similar invoice no + amount (±100)',
        f'{peer} – GSTIN + amount (±100), invoice no and date differ',
        f'{peer} – date + amount (±100), invoice no differs',
        'Multiple matches',
        f'{peer} – invoice details differ',
        f'Not in {peer}',
        'Source exception',
        'Booking and 2B months differ',
    ]

def expected_code(d,o,e,limit):
    if not o:
        if e['fact'] in ('Repeated invoice number','Multiple matches'):return 8
        return 11 if e['fact'] else 10
    if e['fact'] in ('Leading zero or O/0 differs','Zero values'):return 9
    diff=gap(d,o)
    if d['supplier']!=o['supplier']:return 3
    if not same_heads(d,o):return 9
    if d['period']!=o['period']:return 12
    if d['invoice']==o['invoice']:
        if d['date']!=o['date'] or not same_heads(d,o) or diff>limit:return 9
        return 2 if diff else 1
    if not same_heads(d,o) or diff>WIDE:return 9
    if d['date']==o['date'] and not diff:return 4
    if e['fact']=='Similar number':return 5
    return 7 if d['date']==o['date'] else 6

def serial(value):
    return (date.fromisoformat(value)-date(1899,12,30)).days if value else None

def safe(v):
    if v is None:return None
    s=str(v)
    return s

def num(v):return float(v) if v is not None else None

def formulas(i,peer,last,peerpos,j):
    # K resolves the stable pair ID once. Try its original position first, then handle a sort.
    rng=lambda c:f"'{peer}'!${c}$6:${c}${last}"
    def other(c,allow_blank=False):
        x=f'INDEX({rng(c)},K{i})'
        if allow_blank:x=f'IF(COUNT({x})=0,"",{x})'
        return f'=IF(K{i}=0,"",{x})'
    ref=rng('J')
    k=f'=IF(J{i}="",0,IF(INDEX({ref},{peerpos})=J{i},{peerpos},MATCH(J{i},{ref},0)))'
    parts=[k,other('D'),other('F'),other('T',True),other('P',True)]
    # Use unrounded source precision up to six places. Catch offsetting head changes.
    magnitude=','.join(f'ABS({c}{i})' for c in ('AH','AI','AJ','AK','AL','AM'))
    gross=f'IF(COUNT(O{i}:P{i})=2,ABS(ROUND(O{i}-P{i},6)),0)'
    heads=','.join(f'({c}{i}=0)<>({q}{i}=0)' for c,q in zip('UVWX',('AC','AD','AE','AF')))
    mx=f'MAX({magnitude},{gross})'
    issue=f'IF(OR(R{i}="Repeated invoice number",R{i}="Multiple matches"),8,IF(R{i}="",10,11))'
    same=f'IF(OR(F{i}<>M{i},{mx}>Codes!$C$20),9,IF({mx}=0,1,2))'
    alt=f'IF({mx}>Codes!$C$21,9,IF(AND(F{i}=M{i},{mx}=0),4,IF(R{i}="Similar number",5,IF(F{i}=M{i},7,6))))'
    both=f'IF(OR({heads},R{i}="Leading zero or O/0 differs",R{i}="Zero values"),9,IF(D{i}<>L{i},3,IF(G{i}<>AB{i},12,IF(EXACT("I"&B{i},"I"&AA{i}),{same},{alt}))))'
    code=f'=IF(K{i}=0,{issue},IF(COUNT(AH{i}:AM{i})<6,11,{both}))'
    tax=f'=IF(COUNT(U{i}:X{i})=4,SUM(U{i}:X{i}),"")'
    value=f'=IF(COUNT(P{i})=1,P{i},IF(COUNT(T{i},Y{i})=2,T{i}+Y{i},""))'
    orange=[other('B'),other('G')]+[other(c,True) for c in 'UVWX']+[f'=IF(COUNT(AC{i}:AF{i})=4,SUM(AC{i}:AF{i}),"")']
    blue=[]
    for local,far in zip('TUVWXY',('N','AC','AD','AE','AF','AG')):
        a,b=local+str(i),far+str(i)
        delta=f'{a}-{b}' if not j else f'{b}-{a}'
        single=a if not j else '-'+a
        blue.append(f'=IF(COUNT({a})=0,"",IF(K{i}=0,{single},IF(COUNT({b})=0,"",ROUND({delta},6))))')
    flags=[(f'{c}{i}<>0',name) for c,name in zip(('AH','AI','AJ','AK','AL'),('1 Taxable','2 IGST','3 CGST','4 SGST','5 Cess'))]
    flags.extend([(gross+'>0','6 Doc value'),(f'F{i}<>M{i}','7 Date'),(f'D{i}<>L{i}','8 Vendor GSTIN'),(f'NOT(EXACT("I"&B{i},"I"&AA{i}))','9 Invoice no'),(f'G{i}<>AB{i}','10 Month')])
    reason='&'.join(f'IF({test},", {label}","")' for test,label in flags)
    an=f'=IF(K{i}=0,IF(R{i}="","",Q{i}&" – "&R{i}),IF(Q{i}=11,"11 – Missing amount",MID({reason},3,255)))'
    col='CD'[j]
    ao=f'=Q{i}&" – "&IF(AND(Q{i}=11,K{i}=0),R{i},INDEX(Codes!${col}$6:${col}$17,Q{i}))'
    return parts,code,[tax,value]+orange+blue+[an,ao]

def build(views,limit):
    result=[];lines=[]
    line_last=5+sum(len(d['lines']) for view in views for d,_,_ in view if len(d['lines'])>1)
    for j,view in enumerate(views):
        peer=NAMES[1-j];short=('GSTR-2B','ITCR')[j]
        positions={e['pair']:n for n,(_,_,e) in enumerate(views[1-j],1) if e['pair']}
        headers=['Invoice No','My GSTIN','Vendor GSTIN','Vendor Name','Invoice Date','Month','Doc Type',
                 'Source Row','Pair ID','Opposite Index',short+' Vendor GSTIN',short+' Date',short+' Taxable',
                 short+' Reported Value','Reported Value','Reco Code','Source Detail','Source IDs',
                 'Taxable Value','IGST','CGST','SGST','Cess','Tax','Doc Value']
        headers += [short+' '+f for f in ('Invoice No','Month','IGST','CGST','SGST','Cess','Tax')]
        headers += [h+' Difference' for h in ('Taxable','IGST','CGST','SGST','Cess','Tax')]+['Difference Reasons','Reco Remarks']
        rows=[]
        for i,(d,o,e) in enumerate(view,6):
            e['code']=expected_code(d,o,e,limit)
            parts,code,tail=formulas(i,peer,len(views[1-j])+5,positions.get(e['pair'],1),j)
            amounts=[num(d.get(h)) for h in (*HEADS,'gross')]
            if len(d['lines'])>1:
                allocation=len(lines)+1
                for r in d['lines']:
                    lines.append([NAMES[j],safe(r['id']),safe(r['locator']),safe(r['invoice'])]+[num(r.get(h)) for h in (*HEADS,'gross')]+[allocation])
                for idx,c in enumerate('FGHIJK'):
                    ref=f"Lines!${c}$6:${c}${line_last}"
                    key=f"Lines!$L$6:$L${line_last}"
                    amounts[idx]=f'=IF(COUNTIFS({key},{allocation},{ref},"<>")={len(d["lines"])},SUMIF({key},{allocation},{ref}),"")'
            rows.append([safe(d['invoice']),d['recipient'],d['supplier'],safe(d.get('vendor_name')),serial(d['date']),
                serial(d['period']+'-01') if d.get('period') else None,d['doc_type'],safe(d.get('locator')),e['pair'],
                *parts,amounts[-1],code,e['fact'] or None,safe(', '.join(e[SIDES[j]])),*amounts[:5],*tail])
        money=[ord(c)-65 for c in 'NOPTUVWXYZ']+list(range(28,39))
        result.append(dict(name=NAMES[j],title=NAMES[j]+' reconciliation',subtitle='Differences in INR = ITC Register less GSTR-2B. Filter by Reco Code in Q.',headers=headers,rows=rows,numeric=money,working=True,widths=WIDTHS))
    rows=[]
    notes=['Invoice, date and amounts agree','Within the matching limit','Date and amounts agree','Both GSTINs agree',
           'Similar numbers, including punctuation','Different dates within the same FY','Both GSTINs and date agree',
           'No unique allocation','See Difference Reasons','No corresponding document found','See Source Detail','Same document in different months']
    for i,(a,b,note) in enumerate(zip(labels('2B'),labels('ITCR'),notes),6):
        rows.append([i-5,a,b]+[f"=COUNTIF('{s['name']}'!Q$6:Q${len(s['rows'])+5},B{i})" for s in result]+[note])
    rows.append([None,'Total documents',None,'=SUM(E6:E17)','=SUM(F6:F17)',None])
    rows.extend([[None]*6,['Match limit',float(limit),'INR per head, total tax and comparable values',None,None,None],
                 ['Wider limit',float(WIDE),'INR for comparisons only',None,None,None]])
    result.append(dict(name='Codes',title='Reconciliation by reason',subtitle='Counts include each document once. Wider comparisons do not establish ITC eligibility.',headers=['Code','ITC Register remarks','GSTR-2B remarks','ITCR docs','2B docs','Basis'],rows=rows,numeric=[]))
    # Keep one-sided values once. Adding the two detail sheets would duplicate every pair.
    totals=[]
    for gst in sorted({d['recipient'] for view in views for d,_,_ in view}):
        for k,label in enumerate(('Taxable value','IGST','CGST','SGST','Cess','Total tax')):
            i=len(totals)+6
            sums=[];missing=[]
            for source in result[:2]:
                last=len(source['rows'])+5
                name=source['name']
                col='TUVWXY'[k]
                gs=f"'{name}'!$C$6:$C${last}"
                amt=f"'{name}'!${col}$6:${col}${last}"
                sums.append(f'=SUMIF({gs},B{i},{amt})')
                missing.append(f'=SUMPRODUCT(--({gs}=B{i}),--(LEN({amt})=0))')
            totals.append([gst,label,*sums,f'=IF(SUM(G{i}:H{i})>0,"",ROUND(D{i}-E{i},6))',*missing])
    result.append(dict(name='GSTIN totals',title='Amounts by recipient GSTIN',subtitle='ITC Register less GSTR-2B in INR. Each side shows known amounts. A blank difference means an amount is missing.',headers=['My GSTIN','Tax head','ITC Register','GSTR-2B','Difference','ITCR blanks','2B blanks'],rows=totals,numeric=[3,4,5]))

    if lines:result.append(dict(name='Lines',title='Split document detail',subtitle='Only invoices with supported split lines appear here.',headers=['Source','ID','Source row','Invoice No','Taxable','IGST','CGST','SGST','Cess','Reported Value','Allocation'],rows=lines,numeric=list(range(5,11))))
    return result

WIDTHS={'B':25,'C':24,'D':24,'E':34,'F':18,'G':16,'H':19,'I':44,'J':13,'K':15,'L':24,'M':19,'N':20,'O':21,'P':20,'Q':12,'R':32,'S':27,'T':19,'Z':19,'AA':25,'AB':17,'AN':49,'AO':65}

def verify(path,views):
    """Reopen the exact file. Independently compare every allocation and signed difference."""
    def equal(value,want,ref):
        if want is None and value in (None,''):return
        if isinstance(want,(D,int)) and isinstance(value,(float,int)) and abs(D(str(value))-want)<=D('0.000001'):return
        if want!=value:raise ValueError(f'{ref}: expected {want!r}, got {value!r}')
    def amounts(d):
        if not d:return [None]*6
        vals=[d[h] for h in HEADS]
        return vals+[None if None in vals[1:] else sum(vals[1:])]
    import io
    with io.BytesIO(path.getvalue()) as raw, io.BytesIO(path.getvalue()) as formulas_file:
        return _verify_files(raw,formulas_file,views,equal,amounts)

def _verify_files(raw,formulas_file,views,equal,amounts):
    import openpyxl
    w=openpyxl.load_workbook(raw,read_only=True,data_only=True)
    wf=openpyxl.load_workbook(formulas_file,read_only=True,data_only=False)
    try:
        if w.sheetnames[:3]!=[*NAMES,'Codes']:raise ValueError('Missing working sheets')
        counts=list(w['Codes'].values)
        for j,view in enumerate(views):
            sh=w[NAMES[j]];fs=wf[NAMES[j]]
            data=sh.iter_rows(min_row=6,values_only=True)
            fx=fs.iter_rows(min_row=6)
            codes=Counter()
            for i,(row,f,info) in enumerate(zip_longest(data,fx,view),6):
                ref=f'{sh.title} row {i}'
                if row is None or f is None or info is None:raise ValueError(ref+' row count changed')
                if any(f[k].data_type!='f' for k in (*range(10,15),16,*range(24,41))):
                    raise ValueError(ref+' required formula missing')
                d,o,e=info
                codes[e['code']]+=1
                for k,value in [(1,d['invoice']),(2,d['recipient']),(3,d['supplier']),(9,e['pair']),(16,e['code']),
                                (18,', '.join(e[SIDES[j]])),(26,o['invoice'] if o else None),(11,o['supplier'] if o else None)]:
                    equal(row[k],value,ref+' column '+str(k+1))
                if not str(row[40]).startswith(str(e['code'])+' – ') or re.search(r'candidate|review',row[40],re.I):
                    raise ValueError(ref+' incorrect remark')
                if o and (not row[27] or row[27].strftime('%Y-%m')!=o['period']):raise ValueError(ref+' incorrect month')
                if o and d['invoice']!=o['invoice'] and 'Invoice no' not in str(row[39]):raise ValueError(ref+' missing invoice reason')
                for k,(a,b) in enumerate(zip(amounts(d),amounts(o))):
                    equal(row[19+k],a,ref+' source')
                    equal(row[27+k if k else 13],b,ref+' opposite')
                    if not o:b=D(0)
                    delta=None if a is None or b is None else ((b-a) if j else (a-b))
                    equal(row[33+k],delta,ref+' difference '+str(k))
                if any(isinstance(v,str) and v in ('#REF!','#N/A','#VALUE!','#DIV/0!','#NAME?','#NUM!','#NULL!') for v in row):
                    raise ValueError(ref+' Excel error')
            for code in range(1,13):equal(counts[code+4][4+j],codes[code],'Code '+str(code))
            equal(counts[17][4+j],len(view),'Total documents')
        totals=defaultdict(lambda:[D(0),D(0),0,0])
        for j,view in enumerate(views):
            for d,_,_ in view:
                for val,key in zip(amounts(d),('Taxable value','IGST','CGST','SGST','Cess','Total tax')):
                    slot=totals[d['recipient'],key]
                    if val is None:slot[j+2]+=1
                    else:slot[j]+=val
        for row in w['GSTIN totals'].iter_rows(min_row=6,values_only=True):
            a,b,n,m=totals.pop((row[1],row[2]))
            for val,expected in zip(row[3:8],(a,b,None if n+m else a-b,n,m)):
                equal(val,expected,'GSTIN totals '+row[1]+' '+row[2])
        if totals:raise ValueError('Missing GSTIN total')

    finally:
        w.close();wf.close()

def cached_specs(views, limit):
    """Cache only formula positions generated by build, never source text."""
    specs = build(views,limit)
    totals = defaultdict(lambda: [D(0),D(0),0,0])
    counts = []
    def amounts(d):
        if not d: return [None]*6
        vals = [d[h] for h in HEADS]
        return vals + [None if None in vals[1:] else sum(vals[1:])]
    for j,view in enumerate(views):
        pos = {e['pair']:i for i,(_,_,e) in enumerate(views[1-j],1) if e['pair']}
        counts.append(Counter(e['code'] for _,_,e in view))
        cache = specs[j]['cache'] = []
        for d,o,e in view:
            a,b = amounts(d),amounts(o)
            for k,v in enumerate(a):
                slot = totals[d['recipient'],k]
                if v is None: slot[j+2] += 1
                else: slot[j] += v
            delta = [None if x is None or (o and y is None) else
                     ((x-(y if o else 0)) * (-1 if j else 1)) for x,y in zip(a,b)]
            code = e['code']
            reason = f"{code} – {e['fact']}" if e['fact'] else ''
            if o:
                flags = [bool(x) for x in delta[:5]] + [
                    None not in (d.get('gross'),o.get('gross')) and d['gross']!=o['gross'],
                    *[d.get(k)!=o.get(k) for k in ('date','supplier','invoice','period')]]
                reason = ', '.join(s for s,v in zip(('1 Taxable','2 IGST','3 CGST','4 SGST','5 Cess','6 Doc value','7 Date','8 Vendor GSTIN','9 Invoice no','10 Month'),flags) if v)
                if code==11: reason='11 – Missing amount'
            label = e['fact'] if code==11 and not o else labels(('2B','ITCR')[j])[code-1]
            value = d.get('gross')
            if value is None and None not in (a[0],a[5]): value=a[0]+a[5]
            other = o or {}
            m = {10:pos.get(e['pair'],0),11:other.get('supplier'),12:serial(other.get('date')),
                 13:b[0],14:other.get('gross'),16:code,24:a[5],25:value,
                 26:other.get('invoice'),27:serial(other.get('period')+'-01') if other.get('period') else None,
                 39:reason,40:f'{code} – {label}'}
            m.update(enumerate(b[1:]+delta,28))
            if len(d['lines'])>1:
                m.update(enumerate(a[:5],19))
                m[15]=d.get('gross')
            cache.append({k:('' if v is None else float(v) if isinstance(v,D) else v) for k,v in m.items()})
    specs[2]['cache'] = [{4+j:counts[j][i] for j in range(2)} for i in range(1,13)] + [{4:len(views[0]),5:len(views[1])},{},{},{}]
    specs[3]['cache'] = []
    for i,row in enumerate(specs[3]['rows']):
        a,b,n,m = totals[row[0],i%6]
        specs[3]['cache'].append({3:float(a),4:float(b),5:'' if n+m else float(a-b),6:n,7:m})
    return specs
