"""Known-answer tests, all synthetic. Cases exercise both directions from fresh copies."""
import collections as C, copy, json, time
from decimal import Decimal as D
from engine import reconcile, CONFIDENT
from validate_synthetic import fixture,gstin,row

def r(side,j,**x):return row(side,j,42,**x)
def review_map(z,side):
    return {i:rec for rec in z['records'] for i in rec[side]}
def claims(z):
    return {(tuple(sorted(q['books'])),tuple(sorted(q['two_b']))) for q in z['records'] if q['status'] in CONFIDENT}
def src_ids(z,b,t):
    for key,rs in [('books',b),('two_b',t)]:
        assert C.Counter(i for q in z['records'] for i in q[key])==C.Counter(r['id'] for r in rs)
def test(name,b,t,predicate):
    first=reconcile(copy.deepcopy(b),copy.deepcopy(t)); second=reconcile(copy.deepcopy(t),copy.deepcopy(b))
    src_ids(first,b,t);src_ids(second,t,b)
    assert claims(first)=={(right,left) for left,right in claims(second)},name
    assert predicate(first), (name,first['records'][:6])
    assert predicate({'records':[{**r,'books':r['two_b'],'two_b':r['books']} for r in second['records']]}),name+' reversed'
    passed.append(name)
def hint(z,s):
    return any(s in x['method'] for r in z['records'] for x in r.get('candidate_evidence',()))
def single(z,st,n=1):
    return len(z['records'])==n and all(r['status']==st for r in z['records'])
passed=[]
b,t=r('B',1,vendor_name='Registered Supplier Ltd'),r('T',1,vendor_name='SIMILAR WRONG VENDOR')
test('wrong vendor name does not block confirmed document', [b],[t],lambda z:single(z,'Matched') and any('Vendor names differ' in w for w in z['records'][0]['source_warnings']))
b,t=r('B',2,invoice='INV/0007',vendor_name='wrong display name'),r('T',2,invoice='INV-0007',vendor_name='Original Supplier')
test('wrong name and slash versus dash at same date', [b],[t],lambda z:single(z,'Almost matched') and any('Vendor names differ' in w for w in z['records'][0]['source_warnings']))
b,t=r('B',3,vendor_name='Same looking vendor'),r('T',3,supplier=gstin('09'),vendor_name='Same looking vendor')
test('same name different valid supplier GSTIN is not confirmed',[b],[t],lambda z:not claims(z) and hint(z,'supplier GSTIN differs'))
b,t=r('B',4,vendor_name='Same name'),r('T',4,recipient=gstin('07'),vendor_name='Same name')
test('same supplier document date amounts but different recipient never links',[b],[t],lambda z:not claims(z) and all(not(q['books'] and q['two_b']) for q in z['records']) and hint(z,'recipient GSTIN differs'))
b,t=r('B',5,invoice='00O51'),r('T',5,invoice='00051')
test('optical O and zero stay distinct',[b],[t],lambda z:single(z,'Needs review'))
b,t=r('B',6,invoice='0000051'),r('T',6,invoice='51')
test('leading zero identity is never assumed',[b],[t],lambda z:single(z,'Needs review'))
b,t=r('B',7,invoice='DOC/518',date='2026-10-04'),r('T',7,invoice='DOC-518',date='2026-10-08')
test('normalized document and amounts on different days is a lead only',[b],[t],lambda z:not claims(z) and hint(z,'normalized invoice and amounts'))
b,t=r('B',8,invoice='BOOK-518',taxable=D(1100)),r('T',8,invoice='PORTAL-735',taxable=D(1200))
test('equal tax amount does not hide taxable-value divergence',[b],[t],lambda z:not claims(z) and hint(z,'tax heads agree') and len(z['records'])==2)
b,t1,t2=r('B',9,invoice='789'),r('T',91,invoice='X91'),r('T',92,invoice='X92')
test('two equal corroborating amounts are ambiguous',[b],[t1,t2],lambda z:not claims(z) and single(z,'Duplicate / ambiguous',3))
b,t=r('B',10,invoice='BOOK-OLD',date='2026-10-04'),r('T',10,invoice='PRIMARY-NUM',date='2026-10-04')
other=r('B',11,invoice=t['invoice'],date='2026-10-18',igst=D(8000))
test('primary identity conflict keeps alternate date-amount lead without double use',[b,other],[t],lambda z:not claims(z) and hint(z,'same GSTINs, date and amounts') and any(q['status']=='Date mismatch' for q in z['records']))
b,t=r('B',12,invoice='D0001',igst=D(100),gross=D(1)),r('T',12,invoice='D0001',igst=D(100),gross=D(1))
test('identical wrong gross is separately flagged',[b],[t],lambda z:single(z,'Matched') and len(z['records'][0]['source_warnings'])==2)
b,t=r('B',13,invoice='D002',igst=D(100)),r('T',13,invoice='D002',igst=D(0),cgst=D(50),sgst=D(50))
test('net tax equal with wrong tax heads is mismatch',[b],[t],lambda z:single(z,'Mismatch'))
b,t=r('B',14,invoice='D003',igst=None),r('T',14,invoice='D003',igst=D(0))
test('unknown and zero stay separate',[b],[t],lambda z:not claims(z) and single(z,'Needs review',2))
b1,b2,t=r('B',15,split_group='book-source',split_evidence='synthetic same source invoice'),r('B',16,split_group='book-source',split_evidence='synthetic same source invoice'),r('T',15)
for key in ('taxable','igst','cgst','sgst','cess'):b1[key]/=2;b2[key]/=2
test('two supported book lines reconcile to one portal document',[b1,b2],[t],lambda z:single(z,'Matched') and len(z['records'][0]['books'])==2)
t1,t2=copy.deepcopy(t),copy.deepcopy(t)
for j,x in enumerate((t1,t2),1):
 x.update(id=f'TS{j}',split_group='portal-source',split_evidence='synthetic two rates')
 for key in ('taxable','igst','cgst','sgst','cess'):x[key]/=2
test('two-plus-two evidence-backed allocations conserve all four rows',[b1,b2],[t1,t2],lambda z:single(z,'Matched') and len(z['records'][0]['books'])==len(z['records'][0]['two_b'])==2)
u1,u2=[{**r0,'split_evidence':''} for r0 in (b1,b2)]
test('lack of split evidence blocks auto-matching',[u1,u2],[t],lambda z:not claims(z))
for i,kind in enumerate(['amendment','RCM','IMPORT','ISD','reversal','reclaim','history','bad_credit_sign','prior_fy_unknown','future_date'],100):
 b,t,expects,_=fixture(kind,i)
 test(kind,b,t,lambda z,ss=set(expects.values()):not claims(z) and {x['status'] for x in z['records']}==ss)
b,t=r('B',17,invoice='P17',igst=D('100.00')),r('T',17,invoice='P17',igst=D('110.00'))
assert single(reconcile([b],[t],tolerance=D(10)),'Almost matched')
t['igst']+=D('.01')
assert single(reconcile([b],[t],tolerance=D(10)),'Mismatch')
passed.append('exact requested tolerance edge and one paise above')
b=[r('B',str(i),invoice='L-'+str(i)) for i in range(1103)]
t=[r('T',str(i),invoice='R-'+str(i)) for i in range(1103)]
start=time.perf_counter()
test('2,206-row crowded bucket remains reviewable without greedy allocation',b,t,lambda z:not claims(z) and sum(x.get('candidate_bucket_limited',False) for x in z['records'])==2206)
print(json.dumps({'passed':len(passed),'hard_cases':passed,'dense_source_rows':2206,'dense_seconds_both_directions':round(time.perf_counter()-start,2)}))
