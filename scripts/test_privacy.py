"""Synthetic Linux CLI checks. Run from a trusted, isolated test environment."""
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import csv, json, os, subprocess, sys
import openpyxl
from validate_synthetic import gstin,row,payload

HERE=Path(__file__).resolve().parent
SECRET="SYNTHETIC_DO_NOT_EXPORT"
FORMULA='=1+2'
def run_tests(root):
    def call(args,out,success=False):
        def state():
            return {p.name:sha256(p.read_bytes()).digest() for p in root.iterdir()
                    if p.is_file() and not p.is_symlink()}
        before=state()
        proc=subprocess.run([sys.executable,'-I','-B',str(HERE/args[0]),*args[1:],'--output',out],
                            cwd=root,capture_output=True,timeout=25)
        assert not proc.stdout and SECRET.encode() not in proc.stderr
        assert (proc.returncode==0)==success,(args,out,proc.stderr)
        after=state()
        if success:
            assert out.name not in before and out.stat().st_mode & 0o777 == 0o600
            after.pop(out.name)
            with ZipFile(out) as z:
                for name in z.namelist():
                    raw=z.read(name)
                    assert SECRET.encode() not in raw and b'TargetMode="External"' not in raw
        assert before==after
        results.append(success)

    b=root/(SECRET+'.json')
    t=root/'statement.json'
    for p,side in [(b,'books'),(t,'two_b')]:
        record=row(side,1,1,invoice=FORMULA,vendor_name='@TEST',unused=SECRET)
        p.write_text(json.dumps(payload([record],side)))
        p.chmod(0o400)
    monthly=['reconcile.py','--books',b,'--two-b',t]
    for name,extra in [('numbered',[]),('audit',['--audit-layout'])]:
        out=root/(name+'.xlsx')
        call(monthly+extra,out,True)
        wb=openpyxl.load_workbook(out)
        cell=wb.worksheets[0 if not extra else 1]['B6' if not extra else 'F6']
        assert cell.data_type=='s' and cell.value==FORMULA
        values=openpyxl.load_workbook(out,data_only=True)
        assert values.worksheets[0]['D6' if extra else 'Q6'].value==('Matched' if extra else 1)
    c=root/'rows.csv'
    with c.open('w') as f:
        rec=json.loads(b.read_text())['rows'][0]
        writer=csv.DictWriter(f,fieldnames=list(rec))
        writer.writeheader()
        writer.writerow(rec)
    call([*monthly[:2],c,*monthly[3:]],root/'csv.xlsx',True)

    import xlsxwriter
    table=root/'table.xlsx'
    with xlsxwriter.Workbook(str(table),{'in_memory':True,'strings_to_formulas':False}) as writer:
        sh=writer.add_worksheet()
        sh.write_row(0,0,list(rec))
        sh.write_row(1,0,list(rec.values()))
    call([*monthly[:2],table,*monthly[3:]],root/'table-report.xlsx',True)
    invalid=root/'invalid.json'
    invalid.write_text('{"marker":"'+SECRET+'","rows":[],"rows":[]}')
    call([*monthly[:2],invalid,*monthly[3:]],root/'unused.xlsx')
    call([*monthly,'--mapping',invalid],root/'unused.xlsx')
    malformed=root/'malformed.csv'
    malformed.write_text('ignored,ignored\n'+SECRET+',1')
    call([*monthly[:2],malformed,*monthly[3:]],root/'unused.xlsx')
    src=root/'source.xlsx'
    w=openpyxl.Workbook()
    w.properties.creator=SECRET
    a=w.active
    a.title='ITCR'
    a.append(['Vendor GSTIN','Reference','Document Date','Taxable Value','IGST','CGST','SGST'])
    day=datetime(2026,10,1)
    a.append([gstin('29'),'TEST-1',day,1000,180,0,0])
    z=w.create_sheet('2B')
    z.append(['Company GSTIN','Supplier GSTIN','Doc No','Doc Date','Tax Period','Taxable Value (Net)','IGST (Net)','CGST (Net)','SGST (Net)'])
    z.append([gstin(),gstin('29'),'TEST-1',day,day,1000,180,0,0])
    w.save(src)
    src.chmod(0o400)
    simple=['workbook_reco.py','--workbook',src,'--two-b','2B']
    multi=root/'multi.xlsx'
    w2=openpyxl.load_workbook(src)
    second=w2.copy_worksheet(w2['2B'])
    second.title='Later'
    second['C2']='TEST-2'
    w2['ITCR'].append([gstin('29'),'TEST-2',day,600,108,0,0])
    w2['ITCR'].append([gstin('29'),'TEST-2',day,400,72,0,0])
    w2.save(multi)
    call([*simple[:2],multi,*simple[3:],'Later'],root/'split.xlsx',True)
    split=openpyxl.load_workbook(root/'split.xlsx')
    assert split['ITCR']['H3'].value==split['ITCR']['H4'].value==split['Later']['J2'].value=='R0002'
    assert split['ITCR']['I3'].value=='Later'
    old=root/'~checking_simple.xlsx'
    old.write_bytes(b'keep')
    call(simple,root/'simple.xlsx',True)
    saved=openpyxl.load_workbook(root/'simple.xlsx')
    assert saved['ITCR']['H2'].value==saved['2B']['J2'].value=='R0001'
    assert saved['ITCR']['D2'].value==1000 and saved['ITCR']['I2'].value=='2B'
    assert saved['Reco Summary']['B6'].data_type=='f'
    assert old.read_bytes()==b'keep'
    # Two simultaneous publishers must never replace a winner.
    args=[sys.executable,'-I','-B',str(HERE/monthly[0]),*monthly[1:],'--output',root/'race.xlsx']
    jobs=[subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=root) for _ in range(2)]
    for job in jobs:
        stdout,stderr=job.communicate(timeout=45)
        assert not stdout and SECRET.encode() not in stderr
    assert sorted(job.returncode for job in jobs)==[0,1]
    assert openpyxl.load_workbook(root/'race.xlsx',data_only=True).worksheets[0]['Q6'].value==1
    link=root/'link.xlsx'
    link.symlink_to(src)
    dang=root/'dangling.xlsx'
    dang.symlink_to('absent.xlsx')
    folder=root/'folder'
    folder.symlink_to(root)
    for cmd in [monthly,simple]:
        for dest in [src,link,dang,folder/'other.xlsx',root/'..'/root.name/'new.xlsx',root/'bad.csv',root/'simple.xlsx']:
            call(cmd,dest)
        for path in [link,folder/src.name,root/'..'/root.name/src.name]:
            call([*cmd[:2],path,*cmd[3:]],root/'new.xlsx')
    hard=root/'hard.xlsx'
    os.link(src,hard)
    call(simple,hard)
    call(simple,root/'new.xlsx')
    hard.unlink()
    fifo=root/'pipe.xlsx'
    os.mkfifo(fifo)
    call([*simple[:2],fifo,*simple[3:]],root/'new.xlsx')
    bad=root/'bad.xlsx'
    for kind in ('hidden','formula','hyperlink','hiddenrow','comment','extra'):
        v=openpyxl.load_workbook(src)
        s=v.active
        if kind=='hidden': s.sheet_state='hidden'
        if kind=='formula': s['B2']=FORMULA
        if kind=='hyperlink': s['B2'].hyperlink='https://example.invalid/'
        if kind=='hiddenrow': s.row_dimensions[2].hidden=True
        if kind=='comment': s['A2'].comment=openpyxl.comments.Comment(SECRET,'Test')
        if kind=='extra': v.create_sheet('Other')
        v.save(bad)
        call([*simple[:2],bad,*simple[3:]],root/'new.xlsx')
    for name,data in [('../outside',b'x'),('xl/vbaProject.bin',b'x'),
                      ('xl/sharedStrings.xml',b'<!DOCTYPE x><x/>'),
                      ('xl/sharedStrings.xml',b' '*(17<<20))]:
        with ZipFile(src) as zin, ZipFile(bad,'w',8) as zout:
            for part in zin.namelist(): zout.writestr(part,zin.read(part))
            zout.writestr(name,data)
        call([*simple[:2],bad,*simple[3:]],root/'new.xlsx')
    import io,local_io
    from unittest.mock import patch
    for fault in ('fsync','link'):
        with patch.object(os,fault,side_effect=OSError('synthetic failure')):
            try:local_io.publish(root/'failed.xlsx',io.BytesIO(b'test'),[(src,local_io.digest(src.read_bytes()))])
            except OSError:pass
            else:raise AssertionError('fault was ignored')
    try:local_io.publish(root/'failed.xlsx',io.BytesIO(b'test'),[(src,b'wrong digest')])
    except ValueError:pass
    else:raise AssertionError('changed source accepted')
    assert not (root/'failed.xlsx').exists()
    assert not (root/'absent.xlsx').exists()
    assert not list(root.glob('*.manifest.json')) and not list(root.glob('*.png'))

if __name__=='__main__':
    results=[]
    with TemporaryDirectory() as tmp:
        run_tests(Path(tmp))
    print(len(results),'CLI checks,',sum(results),'successful reports')
