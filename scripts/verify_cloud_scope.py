"""Independent acceptance using only artificial rows and a private temporary directory."""
from decimal import Decimal as D
from pathlib import Path
import hashlib,json,subprocess,sys,tempfile
from openpyxl import load_workbook
from validate_synthetic import gstin, fixture, payload
HERE=Path(__file__).resolve().parent
role=lambda r:'Books' if r=='books' else '2B'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def audit(path, exp, headline):
    w=load_workbook(path,read_only=True,data_only=True,keep_links=False)
    assert w['Review']['B3'].value==headline
    review=list(w['Review'].iter_rows(min_row=6,values_only=True))
    assert sum(row[23] or 0 for row in review)==3 and sum(row[24] or 0 for row in review)==3
    controls=list(w['Controls'].iter_rows(min_row=6,values_only=True))
    assert controls and all(abs(D(str(r[8])))<D('.000001') and abs(D(str(r[9])))<D('.000001') for r in controls)
    for side,total in (('Books',D(1200)),('2B',D(1230))):
        assert sum((D(str(row[9])) for row in w[side].iter_rows(min_row=6,values_only=True)),D(0))==total
    w.close()
    f=load_workbook(path,read_only=True,data_only=False,keep_links=False)
    assert all(c[6].data_type=='f' and c[9].data_type=='f' for c in f['Controls'].iter_rows(min_row=6))
    f.close()
    return len(review),len(controls)

with tempfile.TemporaryDirectory(prefix='itcr-synthetic-scope-') as tmp:
    work=Path(tmp);checks={}; B,T=work/'books.json',work/'2b.json'
    recip=[gstin('27'),gstin('07'),gstin('24')]
    vendor=gstin('29')
    def row(i,g,doc,amt,role,day='2026-10-16'):
        return dict(id=i,recipient=g,supplier=vendor,doc_type='INVOICE',invoice=doc,date=day,
                    period='2026-11',taxable='5000.00' if doc=='X' else '1000.00',igst=str(amt),cgst='0',sgst='0',cess='0')
    bs=[row('B1',recip[0],'A1',100,'books'),row('B2',recip[0],'A2',200,'books'),row('BX',recip[1],'X',900,'books')]
    ts=[row('T1',recip[0],'A1',100,'two_b'),row('T2',recip[0],'A2',230,'two_b'),row('TX',recip[2],'X',900,'two_b')]
    def write(path,side,rows,known=True,snapshot=None):
        cleaned=[dict(r) for r in rows]; data={'role':side,'version':1,'rows':cleaned}
        if known:data['period']='2026-11'
        else:
            for r in cleaned:r.pop('period',None)
        if snapshot:data['snapshot_id']=snapshot
        path.write_text(json.dumps(data))
    def run(name,extra=(),fail=False,expect=None):
        p=work/(name+'.xlsx'); hashes=(sha(B),sha(T))
        c=subprocess.run([sys.executable,'-I','-B',str(HERE/'reconcile.py'),'--audit-layout','--books',str(B),'--two-b',str(T),'--output',str(p),
                          '--tolerance','10',*extra],capture_output=True,text=True,timeout=90)
        assert hashes==(sha(B),sha(T))
        if fail:
            assert c.returncode!=0 and not p.exists(),(name,c.stderr)
            checks[name]='refused safely';return None,None
        assert c.returncode==0,(c.returncode,c.stderr)
        assert not p.with_suffix('.manifest.json').exists()
        wb=load_workbook(p,read_only=True,data_only=True,keep_links=False)
        values=list(wb['Review'].iter_rows(min_row=6,values_only=True))
        wb.close()
        return p,values
    def inspect(rows):
        return sorted((r[6] or '',r[7] or '',r[3]) for r in rows)
    write(B,'books',bs,False);write(T,'two_b',ts,False)
    run('metadata_strict_refusal',fail=True)
    pu,u=run('unknown_scope',['--extract-only'])
    assert len(u)==6 and all(r[3]=='Scope unverified' for r in u)
    audit(pu,u,'Confirmed matches: 0. Extract comparison only: return period not verified.')
    write(B,'books',bs);write(T,'two_b',ts,snapshot='synthetic-v1')
    run('strict_differing_gstin_refusal',fail=True)
    pt,m=run('declared_scope',['--extract-only'])
    wanted=[('B1','T1','Matched'),('B2','T2','Mismatch'),('BX','','Scope only'),('','TX','Scope only')]
    assert inspect(m)==sorted(wanted)
    audit(pt,m,'Confirmed matches: 1. Extract diagnostic for 2026-11: one-sided GSTINs separated.')
    ts2=[dict(t) for t in ts];ts2[0]['igst']='110'
    second=work/'snapshot-v2.json';write(second,'two_b',ts2,snapshot='synthetic-v2')
    run('multiple_snapshot_refusal',['--extract-only','--two-b',str(second)],fail=True)
    write(T,'two_b',ts2,snapshot='synthetic-v2')
    p2,m2=run('selected_snapshot_v2',['--extract-only'])
    wanted[0]=('B1','T1','Almost matched')
    assert inspect(m2)==sorted(wanted)
    cb,ct,*_=fixture('exact',423)
    for z in cb+ct:z.update(gross=D('1'))
    B.write_text(json.dumps(payload(cb,'books')))
    T.write_text(json.dumps(payload(ct,'two_b')))
    _,ar=run('same_invalid_gross')
    assert ar[0][3]=='Matched' and ar[0][5].count('reported gross differs')==2
    print('Scope, snapshot isolation, tax totals, mismatches and source warnings passed.')
