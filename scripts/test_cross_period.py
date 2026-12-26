"""Synthetic regressions: a statement-month difference must not erase document evidence."""
from decimal import Decimal as D
from collections import Counter
import json
from engine import reconcile, CONFIDENT, LIMIT
from validate_synthetic import gstin

def row(i,inv,amount='1000',period='2026-10'):
    v=D(amount)
    return dict(id=i,recipient=gstin('27'),supplier=gstin('29'),doc_type='INVOICE',invoice=inv,date='2026-10-10',period=period,taxable=v,igst=v*D('.18'),cgst=D(0),sgst=D(0),cess=D(0))

passed=[]
def test(name,b,t,wanted):
    for reverse in (False,True):
        first,second=(t,b) if reverse else (b,t)
        z=reconcile(first,second)
        links={(tuple(r['books']),tuple(r['two_b'])) for r in z['records'] if r['status']=='Timing difference'}
        expect={(y,x) for x,y in wanted} if reverse else wanted
        assert links==expect,(name,reverse,z['records'])
        for side,src in [('books',first),('two_b',second)]:
            assert Counter(i for r in z['records'] for i in r[side])==Counter(r['id'] for r in src)
        assert not z['controls']['unaccounted_rows'] and not z['controls']['reused_rows']
        assert all(r['status'] not in CONFIDENT for r in z['records'] if r['status']=='Timing difference')
    passed.append(name)

test('single unique different invoice, different statement months',[row('B1','A')],[row('T1','X',period='2026-11')],{(('B1',),('T1',))})
test('multiple unique amount/date pairs across statement months',[row('B1','A'),row('B2','B','2000')],[row('T1','X',period='2026-11'),row('T2','Y','2000','2026-11')],{(('B1',),('T1',)),(('B2',),('T2',))})
test('tied cross-period alternatives remain ambiguous',[row('B1','A')],[row('T1','X',period='2026-11'),row('T2','Y',period='2026-11')],set())
test('same-period and cross-period alternatives compete',[row('B1','A')],[row('T1','X'),row('T2','Y',period='2026-11')],set())
test('primary identity conflict cannot be bypassed',[row('B1','A')],[row('T1','A','1200','2026-11'),row('T2','X',period='2026-11')],set())
b=row('B1','A');t=row('T1','X',period='2026-11');t['igst']+=D(5)
test('inclusive five-rupee tax difference with timing held separately',[b],[t],{(('B1',),('T1',))})
t=dict(t,igst=t['igst']+D('.01'))
test('over five rupees cannot be recovered as timing match',[b],[t],set())
assert LIMIT==D(5)
print(json.dumps({'tests':len(passed),'directions':2,'passed':passed,'production_tolerance':str(LIMIT)}))
