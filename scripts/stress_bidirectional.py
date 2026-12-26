"""Synthetic two-way workload through the monthly CLI."""
from __future__ import annotations
from collections import Counter
from decimal import Decimal as D
from functools import lru_cache
from pathlib import Path
import argparse,hashlib,json,subprocess,sys,tempfile,time
# This module never accepts client paths; only synthetic export directories are created.
ROOT=Path(__file__).resolve().parent
H=('taxable','igst','cgst','sgst','cess')
ZERO=D(0)
N=200_000
@lru_cache(maxsize=32)
def req(j):
    from validate_synthetic import gstin
    return gstin(('27','29','24','07')[j%4],1+j//4)
def seller(n):
    # Generate arbitrary PAN-shaped synthetic keys, not known client registrations.
    chars='0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    q,v=divmod(n,10_000); state=('09','08','23','10','12','18','19','20','22','03','01','36','37','33','26','21','30','32','34','35')[q%20]
    num=chars[1+q//20]
    first=f'{state}ABCXY{v:04d}G{num}Z'
    total=0
    for j,char in enumerate(reversed(first)):
        x=chars.index(char)*(2 if j%2==0 else 1);total+=x//36+x%36
    return first+chars[(-total)%36]

def build(i):
    k=i%20; buyer=req((i//20)%4); sup=seller(i)
    v=D(1000+i*100); t=v*D('0.18')
    date=f'2026-11-{1+i%28:02d}'
    common={'recipient':buyer,'supplier':sup,'doc_type':'INVOICE','invoice':f'INV-{i:08d}',
            'date':date,'period':'2026-11','taxable':v,'igst':t,'cgst':ZERO,'sgst':ZERO,'cess':ZERO,'section':'normal'}
    b=dict(common,id=f'B{i}',locator=f'synthetic Books row {i+1}',vendor_name=f'Synthetic Supplier {i%317}')
    g=dict(common,id=f'T{i}',locator=f'synthetic 2B row {i+1}',vendor_name=f'Synthetic Supplier {i%317}')
    if k==1:g['vendor_name']='Different synthetic trade name'
    elif k==2:b['vendor_name']=''
    elif k==3:g['vendor_name']='Scrambled synthetic master label'
    elif k==4:b['invoice']=g['invoice']=f'{i:010d}'
    elif k==5:b['invoice']=g['invoice']=f'0/{i:08d}'
    elif k==6:g['vendor_name']=g['vendor_name'].upper()
    elif k==7:g['igst']+=D('0.10')
    elif k==8:g['date']=f'2026-11-{1+(i+1)%28:02d}'
    elif k==9:g.update(invoice=f'POSTED/{i:08d}',vendor_name='Wrong synthetic name as exported')
    elif k==10:g['igst']+=D('10.01')
    elif k==11:
        b['doc_type']=g['doc_type']='CREDIT_NOTE'
        for r in (b,g):
            for h in H:r[h]=-r[h]
    elif k==12:b['doc_type']=g['doc_type']='DEBIT_NOTE'
    elif k==13:g['recipient']=req((i//20+1)%4)
    elif k==14:g['supplier']=seller(i+200_000)
    elif k==15:g['invoice']=f'OTHER-{i:08d}';g['taxable']+=D(200);g['igst']+=D(50)
    elif k==16:b['doc_type']=g['doc_type']='CREDIT_NOTE'  # unsupported positive sign
    elif k==17:b['amendment']=g['amendment']=True
    elif k==18:g['invoice']=f'MISMATCH-{i:08d}';g['taxable']+=D(250)
    elif k==19:b['section']=g['section']='RCM'
    return b,g

PAIRS={0:'Matched',1:'Matched',2:'Matched',3:'Matched',4:'Matched',5:'Matched',6:'Matched',7:'Almost matched',
       8:'Date mismatch',9:'Almost matched',10:'Mismatch',11:'Matched',12:'Matched'}
SINGLE_SPEC={13:'only',14:'only',15:'only',16:'Needs review',17:'Amendment review',18:'only',19:'RCM review'}

import csv,zipfile,re
# Pattern matches this harness's controlled, single-line synthetic XML cells only.
VALUES=re.compile(rb'<(?:t xml:space="preserve"|v)>([^<]*)</(?:t|v)>')

def check(path,n,expected,reverse):
    statuses=Counter()
    with zipfile.ZipFile(path) as z:
        for sheet in range(1,5):
            count=0
            seen=[bytearray(n),bytearray(n)]
            sums=[D(0)]*5
            with z.open(f'xl/worksheets/sheet{sheet}.xml') as f:
                for line in f:
                    if not line.startswith(b'<row '):continue
                    count+=1
                    if count<=2:continue
                    vals=[v.decode() for v in VALUES.findall(line)]
                    if sheet==1:
                        st=vals[1];statuses[st]+=1
                        pair=[]
                        for j,rid in enumerate(vals[4:6]):
                            if not rid:continue
                            assert rid[0]=='BT'[j^int(reverse)]
                            i=int(rid[1:])
                            assert 0<=i<n and not seen[j][i]
                            seen[j][i]=1;pair.append(i)
                        k=pair[0]%20
                        if k in PAIRS:assert pair==[pair[0]]*2 and st==PAIRS[k],(pair,st)
                        else:
                            want=SINGLE_SPEC[k]
                            if want=='only':want='Only in ITCR' if vals[4] else 'Only in 2B'
                            assert len(pair)==1 and st==want,(pair,st)
                        for m in range(5):assert D(vals[6+m])-D(vals[11+m])==D(vals[16+m])
                    elif sheet in (2,3):
                        for m in range(5):sums[m]+=D(vals[7+m])
                    else:
                        j,k=divmod(count-3,6)
                        assert D(vals[2])==D(vals[3])==(n if k==5 else expected[j][k])
                        assert D(vals[4])==0 and vals[5]=='0'
            if sheet==1:assert all(all(x) for x in seen)
            elif sheet<4:assert count-2==n and sums==expected[sheet-2]
            else:assert count==14
    return dict(statuses)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--rows',type=int,default=N)
    n=p.parse_args().rows
    if not __debug__ or n%80 or not 80<=n<=N:raise ValueError('Use a multiple of 80 from 80 to 200000')
    with tempfile.TemporaryDirectory() as d:
        paths=[Path(d)/x for x in ('a.csv','b.csv')]
        totals=[[D(0)]*5 for _ in paths]
        fields=['id','recipient','supplier','doc_type','invoice','date','period',*H,'section','vendor_name','amendment']
        with paths[0].open('x',newline='') as a, paths[1].open('x',newline='') as b:
            writers=[csv.DictWriter(f,fields,extrasaction='ignore') for f in (a,b)]
            for w in writers:w.writeheader()
            for i in range(n):
                for j,r in enumerate(build(i)):
                    writers[j].writerow(r)
                    for k,h in enumerate(H):totals[j][k]+=r[h]
        digests=lambda:[hashlib.sha256(p.read_bytes()).digest() for p in paths]
        original=digests()
        for j in (0,1):
            out=Path(d)/f'out{j}.xlsx'
            start=time.monotonic()
            subprocess.run([sys.executable,'-I','-B',ROOT/'reconcile.py','--large-layout','--books',paths[j],'--two-b',paths[1-j],'--output',out],check=True,timeout=1800)
            elapsed=time.monotonic()-start
            assert digests()==original
            expected=totals[::1-2*j]
            statuses=check(out,n,expected,j)
            print(json.dumps(dict(rows_per_side=n,reverse=bool(j),seconds=round(elapsed,2),bytes=out.stat().st_size,totals=expected,statuses=statuses),default=str),flush=True)
if __name__=='__main__':main()
