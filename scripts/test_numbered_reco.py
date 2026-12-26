"""Artificial cases for the default working. Run without client data."""
from pathlib import Path
from tempfile import TemporaryDirectory
from decimal import Decimal as D
import subprocess,sys,json
from validate_synthetic import row,gstin,payload
from numbered_reco import compare_groups,build
from engine import reconcile

def cases():
    b=[];t=[]
    for i in range(1,15):
        a=row('B',i,i*100,invoice=f'GST/{i:03}',vendor_name='Example Supplies')
        z=dict(a,id='T'+str(i))
        if i==2:z['igst']+=5
        if i==3:z['supplier']=gstin('07')
        if i==4:z['invoice']='OTHER-408'
        if i==5:z.update(invoice='GST-005',taxable=z['taxable']+100)
        if i==6:z.update(invoice='OTHER-601',date='2026-10-02',igst=z['igst']+34)
        if i==7:z.update(invoice='OTHER-705',igst=z['igst']-10)
        if i==8:b.append(dict(a,id='B8-2'))
        if i==9:z.update(igst=D(0),cgst=z['igst']/2,sgst=z['igst']/2)
        if i==10:b.append(a);continue
        if i==11:a['igst']=None
        if i==12:t.append(z);continue
        if i==13:
            a.update(split_group='G13',split_evidence='Two tax lines',taxable=a['taxable']/2,igst=a['igst']/2)
            b.append(dict(a,id='B13-2'))
        if i==14:
            for r in [a,z]:r.update(doc_type='CREDIT_NOTE',taxable=-r['taxable'],igst=-r['igst'])
        b.append(a);t.append(z)
    return b,list(reversed(t))

def check():
    b,t=cases()
    for x,y in ((b,t),(t,b)):
        v,l=compare_groups(x,y,reconcile(x,y))
        build(v,D(5))
        codes={i:e['code'] for e in l for s in ('books','two_b') for i in e[s]}
        assert [codes['B'+str(n)] for n in range(1,12)]==list(range(1,12)),codes
        assert codes['T12']==10 and codes['B13-2']==codes['T13']==codes['T14']==1
        assert codes['B8-2']==codes['T8']==8
        for e in l:
            if e['code'] in (3,5,6,7):assert e['basis']=='Comparison only'
    a=b[0];z=dict(a,id='Z',invoice='NEW',taxable=a['taxable']+D('100.01'))
    for zs in ([z],[dict(z,recipient=gstin('07'))],[dict(z,taxable=a['taxable']+35),dict(z,id='Y',taxable=a['taxable']+36)]):
        v,l=compare_groups([a],zs,reconcile([a],zs))
        assert not any(e['pair'] for e in l)
    print('Two-way codes, splits, blocked ties and limits passed.')

def files(folder):
    b,t=cases()
    for name,records in (('books',b),('two_b',t)):
        with (folder/(name+'.json')).open('x',encoding='utf-8') as f:json.dump(payload(records,name),f)

if __name__=='__main__':
    check()
    with TemporaryDirectory() as folder:
        root=Path(folder)
        files(root)
        subprocess.run([sys.executable,'-I','-B',str(Path(__file__).with_name('reconcile.py')),'--books',str(root/'books.json'),'--two-b',str(root/'two_b.json'),'--out',str(root/'sample.xlsx')],check=True)
