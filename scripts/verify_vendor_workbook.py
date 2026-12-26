"""Reopen an artificial XLSX-to-XLSX vendor-name test through the public CLI."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,sys,subprocess,hashlib
import openpyxl
from validate_synthetic import gstin
headers=['Company GSTIN','Supplier GSTIN','Supplier Name','Invoice No','Invoice Date','Document Type','Tax period','Taxable Value','IGST','CGST','SGST','Cess']
base=['',gstin('29'),'Synthetic vendor as per books','000XZ','2026-11-11','Invoice','2026-11',1000,180,0,0,0]
base[0]=gstin('27')
with TemporaryDirectory(prefix='itcr-vendor-artificial-') as d:
    p=Path(d)
    b,t,o=(p/fn for fn in ['b.xlsx','t.xlsx','o.xlsx'])
    for p1,n in ((b,'Synthetic Books Vendor'),(t,'Incorrect Portal Vendor Name')):
        w=openpyxl.Workbook(); s=w.active; s.title='Data'
        s['A1']='Synthetic only'
        s.append(headers);s.append(base[:2]+[n]+base[3:]);w.save(p1);w.close()
    h=tuple(hashlib.sha256(p1.read_bytes()).hexdigest() for p1 in (b,t))
    job=subprocess.run([sys.executable,'-I','-B',str(Path(__file__).parent/'reconcile.py'),'--audit-layout','--books',str(b),'--two-b',str(t),'--output',str(o)],capture_output=True,text=True,check=True,timeout=90)
    w=openpyxl.load_workbook(o,read_only=True,data_only=True)
    row=next(w['Review'].iter_rows(min_row=6,values_only=True))
    assert row[3]=='Matched'
    assert row[25:27]==('Synthetic Books Vendor','Incorrect Portal Vendor Name'),row[25:27]
    assert 'Vendor names differ' in row[5]
    assert w['Books']['F6'].value==w['2B']['F6'].value=='000XZ'
    assert int(row[23])==int(row[24])==1 and tuple(row[18:23])==(0,0,0,0,0)
    assert 'Confirmed matches: 1' in w['Review']['B3'].value
    w.close()
    assert h==tuple(hashlib.sha256(p1.read_bytes()).hexdigest() for p1 in (b,t))
    print(json.dumps({'vendor_workbook_reopened':True,'confirmed_matches':1,
                      'vendor_names_preserved':True,'name_difference_flagged':True,'input_hashes_untouched':True}))
