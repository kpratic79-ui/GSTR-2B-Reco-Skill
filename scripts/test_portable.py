"""Synthetic cross-platform entry point, layout, cached arithmetic and path checks."""
import sys, subprocess, hashlib
from pathlib import Path
from datetime import datetime
from tempfile import TemporaryDirectory
import openpyxl, xlsxwriter
from windows_io import components
from validate_synthetic import gstin

def test():
    unsafe=[r'C:relative.xlsx',r'\\server\share\x.xlsx',r'\\?\C:\x.xlsx',
            r'C:\a\..\x.xlsx',r'C:\a.xlsx:stream',r'C:\NUL.xlsx',
            r'C:\a.\x.xlsx',r'C:\SHORT~1\x.xlsx',r'C:\COM1.txt',r'\rooted.xlsx']
    for v in unsafe:
        try:components(v)
        except ValueError:pass
        else:raise AssertionError(v)
    for v in (r'C:\Private Folder\file.xlsx','relative.xlsx'):components(v)
    with TemporaryDirectory() as d:
        root=Path(d)
        source=root/'data.xlsx'
        def make(formula):
            with xlsxwriter.Workbook(str(source),{'in_memory':True}) as w:
                date=w.add_format({'num_format':'dd-mm-yyyy'})
                fmt=w.add_format({'num_format':'#,##0.00'})
                for j,name in enumerate(('ITCR','Statement')):
                    ws=w.add_worksheet(name)
                    ws.set_column('A:A',26)
                    ws.merge_range('A1:C1','Synthetic case',None)
                    ws.freeze_panes(3,1)
                    fields=['Company GSTIN','Supplier GSTIN','Doc No' if j else 'Invoice No',
                            'Doc Date' if j else 'Document Date','Tax Period']
                    ws.write_row(2,0,fields+[k+(' (Net)' if j else '') for k in ['Taxable Value','IGST','CGST','SGST']])
                    ws.write_row(3,0,[gstin(),gstin('29'),'CASE-1'])
                    ws.write_datetime(3,3,datetime(2026,10,1),date)
                    ws.write_datetime(3,4,datetime(2026,10,1),date)
                    ws.write_number(3,5,1000,fmt)
                    ws.write_formula(3,6,formula,fmt,180)
                    ws.write_row(3,7,[0,0])
                    ws.autofilter('A3:I4')
                w.add_worksheet('Other').write_string(0,0,'EXCLUDED')
        def invoke(dest,*opts):
            before=hashlib.sha256(source.read_bytes()).digest()
            p=subprocess.run([sys.executable,'-I','-B',Path(__file__).with_name('workbook_reco.py'),
                '--workbook',source,'--two-b','Statement','--output',dest,'--selected-only',*opts],
                capture_output=True,timeout=60)
            assert hashlib.sha256(source.read_bytes()).digest()==before
            return p.returncode
        out=root/'new.xlsx'
        make('=F4*0.18')
        assert invoke(out) and not out.exists()
        opt='--cached-arithmetic'
        assert invoke(out,opt)==0
        saved=openpyxl.load_workbook(out)
        assert saved.sheetnames==['ITCR','Statement','Reco Summary']
        a=saved['ITCR']
        assert a['G4'].value==180 and a['G4'].data_type=='n' and a['F4'].number_format=='#,##0.00'
        assert a.freeze_panes=='B4' and 'A1:C1' in a.merged_cells and a.column_dimensions['A'].width>=26
        assert a['J4'].value=='R0001' and a['Y4'].data_type=='f'
        assert openpyxl.load_workbook(out,data_only=True)['ITCR']['Y4'].value=='Matched'
        before=out.read_bytes()
        assert invoke(out,opt) and invoke(source,opt) and before==out.read_bytes()
        make('=SUM(F4)')
        bad=root/'blocked.xlsx'
        assert invoke(bad,opt) and not bad.exists()
        assert set(root.iterdir())=={out,source}
    print('Path policy, layout, selected sheets, caches, input hash and non-replacement passed.')
if __name__=='__main__':test()
