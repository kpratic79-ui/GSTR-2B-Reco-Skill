"""Reproducible synthetic validation; never searches for or opens client inputs."""
from __future__ import annotations
import collections, copy, hashlib, json, random, time
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEADS = ('taxable','igst','cgst','sgst','cess')
CONFIDENT = {'Matched', 'Almost matched'}

def gstin(state='27', entity=1):
    alphabet='0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    base=state+'ABCDE'+'1234'+'F'+alphabet[entity]+'Z'
    factor=2; total=0
    for char in reversed(base):
        product=alphabet.index(char)*factor
        total += product//36+product%36
        factor=1 if factor==2 else 2
    return base+alphabet[(36-total%36)%36]

def row(side, ident, case, **changes):
    taxable=D(1000+(case%100000)*10)
    r=dict(id=f'{side}{ident}',recipient=gstin('27'),supplier=gstin('29'),
           doc_type='INVOICE',invoice=f'INV-{case:07d}',date=f'2026-10-{1+case%28:02d}',
           period='2026-10',taxable=taxable,igst=taxable*D('0.18'),
           cgst=D(0),sgst=D(0),cess=D(0),section='normal',
           locator=f'synthetic:{side}:row:{ident}',raw={'fixture':str(case)})
    r.update(changes)
    return r

def fixture(kind, number):
    b=row('B',f'{number:07d}',number); t=row('T',f'{number:07d}',number)
    books=[b]; two=[t]; status='Matched';special_links=None
    if kind=='plus5': b['igst']+=D(5);status='Almost matched'
    elif kind=='minus5': b['igst']-=D(5);status='Almost matched'
    elif kind=='over5':b['igst']+=D('5.01');status='Mismatch'
    elif kind=='taxable5':b['taxable']+=D(5);status='Almost matched'
    elif kind=='taxable_over5':b['taxable']+=D('5.01');status='Mismatch'
    elif kind=='fraction':b['igst']+=D('0.01');status='Almost matched'
    elif kind=='alt_number':t['invoice']=f'ALT-{number}';status='Almost matched'
    elif kind=='separator':t['invoice']=b['invoice'].replace('-','/');status='Almost matched'
    elif kind=='zero':
        for h in HEADS:b[h]=t[h]=D(0)
    elif kind=='cess5':b['cess']=D(8);t['cess']=D(3);status='Almost matched'
    elif kind=='head_presence':b['cess']=D(1);status='Mismatch'
    elif kind=='heads_offset':
        b.update(igst=D(120),cgst=D(30));t.update(igst=D(100),cgst=D(50));status='Mismatch'
    elif kind=='heads_total8':
        b.update(igst=D(0),cgst=D(54),sgst=D(54));t.update(igst=D(0),cgst=D(50),sgst=D(50));status='Mismatch'
    elif kind=='head_swap':
        b.update(igst=D(100));t.update(igst=D(0),cgst=D(50),sgst=D(50));status='Mismatch'
    elif kind=='date':t['date']='2026-09-30';status='Date mismatch'
    elif kind=='timing':t['period']='2026-09';b['date']=t['date']='2026-09-01';status='Timing difference'
    elif kind=='amendment':b['amendment']=t['amendment']=True;status='Amendment review'
    elif kind in ('RCM','IMPORT','ISD'):b['section']=t['section']=kind;status=f'{kind} review'
    elif kind=='credit':
        b['doc_type']=t['doc_type']='CREDIT_NOTE'
        for h in HEADS:b[h]=-b[h];t[h]=-t[h]
    elif kind=='bad_credit_sign':b['doc_type']=t['doc_type']='CREDIT_NOTE';status='Needs review'
    elif kind=='debit':b['doc_type']=t['doc_type']='DEBIT_NOTE'
    elif kind=='missing':b['igst']=None;status='Needs review'
    elif kind=='bad_gstin':b['supplier']=t['supplier']=gstin('29')[:-1]+'!';status='Needs review'
    elif kind=='history':b['history']=t['history']='unverified_prior';status='History review'
    elif kind=='reversal':b['history']=t['history']='unlinked_reversal';status='History review'
    elif kind=='reclaim':b['history']=t['history']='unlinked_reclaim';status='History review'
    elif kind=='eligibility':b['eligibility']=t['eligibility']='blocked';status='Eligibility review'
    elif kind=='lookalike':b['invoice']='O01';t['invoice']='001';status='Needs review'
    elif kind=='leadingzero':b['invoice']='001';t['invoice']='1';status='Needs review'
    elif kind=='bad_date':b['date']=t['date']='2026-13-32';status='Needs review'
    elif kind=='unsupported':b['section']=t['section']='UNKNOWN';status='Needs review'
    elif kind=='pos_inter':b['pos']=t['pos']='27'
    elif kind=='pos_intrastate_wrong':b['pos']=t['pos']='29';status='Needs review'
    elif kind=='pos_interstate_wrong':
        b['pos']=t['pos']='27'
        b.update(igst=D(0),cgst=D(50),sgst=D(50));t.update(igst=D(0),cgst=D(50),sgst=D(50));status='Needs review'
    elif kind=='pos_invalid':b['pos']=t['pos']='Gujarat';status='Needs review'
    elif kind in ('reused_year','repeated_recipient','repeated_supplier'):
        b2=copy.deepcopy(b);t2=copy.deepcopy(t);b2['id']+='R';t2['id']+='R'
        if kind=='reused_year':b2['date']=t2['date']='2025-10-01';b2['history']=t2['history']='verified_unclaimed'
        elif kind=='repeated_recipient':b2['recipient']=t2['recipient']=gstin('07')
        else:b2['supplier']=t2['supplier']=gstin('07')
        books.append(b2);two.append(t2)
        special_links={((b['id'],),(t['id'],)),((b2['id'],),(t2['id'],))}
    elif kind=='inconsistent_split':
        b['split_group']='broken';b['split_evidence']='synthetic stated split'
        b2=copy.deepcopy(b);b2['id']+='S';b2['invoice']+='DIFFERENT';books.append(b2);status='Needs review'
    elif kind=='prior_fy_unknown':b['date']=t['date']='2025-03-01';status='History review'
    elif kind=='prior_fy_verified':b['date']=t['date']='2025-03-01';b['history']=t['history']='verified_unclaimed'
    elif kind=='future_date':b['date']=t['date']='2026-11-01';status='Needs review'
    elif kind=='only_books':two=[];status='Only in ITCR'
    elif kind=='only_2b':books=[];status='Only in 2B'
    elif kind=='duplicate':
        clone=copy.deepcopy(b);clone['id']+='D';books.append(clone);status='Duplicate / ambiguous'
    elif kind=='ambiguous':
        b['invoice']=f'BOOK-{number}';t['invoice']=f'TAX-{number}'
        clone=copy.deepcopy(t);clone['id']+='D';clone['invoice']+='D';two.append(clone);status='Duplicate / ambiguous'
    elif kind=='split':
        for z in [b,t]:z.update(split_group=f'S{number}',split_evidence='Explicit synthetic split ledger evidence')
        clone=copy.deepcopy(b);clone['id']+='S'
        for h in HEADS:
            b[h]/=2;clone[h]=b[h]
        books.append(clone)
    elif kind!='exact':raise ValueError(kind)
    expected={z['id']:status for z in books+two}
    links=special_links if special_links is not None else {(tuple(sorted(z['id'] for z in books)),tuple(sorted(z['id'] for z in two)))} if status in CONFIDENT else set()
    return books,two,expected,links

KINDS=('exact','plus5','minus5','over5','taxable5','taxable_over5','fraction','alt_number','separator','zero','cess5','head_presence','heads_offset','heads_total8','head_swap','date','timing','amendment','RCM','IMPORT','ISD','credit','bad_credit_sign','debit','missing','bad_gstin','only_books','only_2b','duplicate','ambiguous','split','history','reversal','reclaim','eligibility','lookalike','leadingzero','bad_date','unsupported','pos_inter','pos_intrastate_wrong','pos_interstate_wrong','pos_invalid','reused_year','repeated_recipient','repeated_supplier','inconsistent_split','prior_fy_unknown','prior_fy_verified','future_date')

def metrics(books,two,result,expected,links):
    seen=collections.Counter(); actual={}; got=set()
    for rec in result['records']:
        bids=rec.get('books',[]);tids=rec.get('two_b',[])
        for ident in bids+tids:
            seen[ident]+=1;actual[ident]=rec['status']
        if rec['status'] in CONFIDENT:got.add((tuple(sorted(bids)),tuple(sorted(tids))))
    ids=[r['id'] for r in books+two]
    assert set(seen)==set(ids) and all(n==1 for n in seen.values()), ('lost/reused',seen)
    wrong=got-links;missed=links-got
    status_errors={k:(expected[k],actual.get(k)) for k in expected if expected[k]!=actual.get(k)}
    totals={name:{h:sum((r[h] for r in rows if r[h] is not None),D(0)) for h in HEADS} for name,rows in [('books',books),('two_b',two)]}
    controls=result['controls']
    for name,rows in [('books',books),('two_b',two)]:
        assert controls[name]['count']==len(rows)
        for h in HEADS:assert D(str(controls[name]['totals'][h]))==totals[name][h],(name,h)
    residual={h:totals['books'][h]-totals['two_b'][h] for h in HEADS}
    for h in HEADS:assert D(str(controls['residual'][h]))==residual[h],h
    # Independently rebuild population amounts from source IDs assigned to output records.
    by_id={r['id']:r for r in books+two}
    for side in ('books','two_b'):
        for h in HEADS:
            assigned=sum((by_id[i][h] for rec in result['records'] for i in rec[side] if by_id[i][h] is not None),D(0))
            assert assigned==totals[side][h],('unaccounted rupees',side,h)
    assert controls['unaccounted_rows']==0 and controls['reused_rows']==0
    return {'false_confident':len(wrong),'missed_qualified':len(missed),'status_errors':status_errors,'unaccounted_rows':0,'reused_rows':0,'unaccounted_amounts':{h:'0' for h in HEADS},'raw_books_minus_2b_residual':{h:str(v) for h,v in residual.items()}}

def run_engine_suite():
    from engine import reconcile
    start=time.perf_counter();failures=[];cases=[]
    for seed,rounds in [(20261214,30),(917431,10)]:
        rng=random.Random(seed)
        for repetition in range(rounds):
            for offset,kind in enumerate(KINDS):
                number=(100000 if seed==917431 else 0)+repetition*len(KINDS)+offset+1
                books,two,expected,links=fixture(kind,number)
                rng.shuffle(books);rng.shuffle(two)
                try:
                    result=reconcile(books,two);m=metrics(books,two,result,expected,links)
                    if m['false_confident'] or m['missed_qualified'] or m['status_errors']:failures.append({'kind':kind,'number':number,**m})
                except Exception as exc:failures.append({'kind':kind,'number':number,'error':repr(exc)})
                cases.append({'seed':seed,'number':number,'kind':kind})
    faults=[]
    b,t,e,l=fixture('exact',99);valid=reconcile(b,t)
    for name in ('omitted_assignment','reused_assignment','wrong_input_total','wrong_residual'):
        mutated=copy.deepcopy(valid)
        if name=='omitted_assignment':mutated['records'][0]['books']=[]
        elif name=='reused_assignment':mutated['records'].append(copy.deepcopy(mutated['records'][0]))
        elif name=='wrong_input_total':mutated['controls']['books']['totals']['igst']='999999'
        else:mutated['controls']['residual']['igst']='1'
        try:metrics(b,t,mutated,e,l)
        except AssertionError:faults.append({'fault':name,'caught':True})
        else:failures.append({'fault':name,'error':'Invariant checker accepted injected fault'})
    return {'cases':len(cases),'development_cases':30*len(KINDS),'held_out_cases':10*len(KINDS),'scenario_digest':hashlib.sha256(json.dumps(cases,sort_keys=True).encode()).hexdigest(),'seconds':time.perf_counter()-start,'invariant_fault_injections':faults,'failures':failures}

def payload(rows,role):
    clean=[]
    for r in rows:
        clean.append({k:str(v) if isinstance(v,D) else v for k,v in r.items() if k not in ('raw','locator')})
    return {'role':role,'period':'2026-10','rows':clean}


if __name__=='__main__':
    result=run_engine_suite()
    print(result)
    if result['failures']: raise SystemExit(1)
