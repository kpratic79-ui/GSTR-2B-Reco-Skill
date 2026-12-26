"""Large monthly working. Stream inline cells into a compressed memory buffer."""
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape
from string import ascii_uppercase
import re
import xlsxwriter
from local_io import require
from engine import HEADS

def text(value):
    v=str(value)
    require(len(v)<=32767 and not re.search(r'[\x00-\x08\x0b-\x1f\ufffe\uffff]',v))
    return escape(re.sub(r'_(?=x[0-9a-fA-F]{4}_)','_x005F_',v)).replace('\r','&#13;')

def report(out, books, statement, result, controls):
    template=BytesIO()
    sheets=['Review','Books','2B','Controls']
    with xlsxwriter.Workbook(template,{'in_memory':True}) as wb:
        header=wb.add_format({'bold':True,'font_color':'white','bg_color':'#17365D'})
        money=wb.add_format({'num_format':'#,##0.00####;[Red](#,##0.00####);0.00'})
        for title in sheets:
            s=wb.add_worksheet(title)
            s.write_string(0,0,'Title',header)
            s.write_number(1,0,1,money)
            s.set_column(0,21,21)
            s.set_column(3,3,45)
            s.freeze_panes(5,2)
    ids=[{r['id']:n for n,r in enumerate(rows,6)} for rows in (books,statement)]
    assigned=[{},{}]
    sides=('books','two_b')
    def review():
        for i,rec in enumerate(result['records'],6):
            values=[i-5,rec['status'],rec['method'],rec['reason']]
            for j,key in enumerate(sides):
                values.append(', '.join(rec[key]))
                for rid in rec[key]: assigned[j][rid]=(i-5,rec['status'])
            totals=[]
            for j,key in enumerate(sides):
                positions=[ids[j][rid] for rid in rec[key]]
                for h,col in zip(HEADS,'HIJKL'):
                    pieces=[(books,statement)[j][n-6][h] for n in positions]
                    total=None if None in pieces else sum(pieces,Decimal(0))
                    totals.append(total)
                    if len(positions)==1 and total is not None:
                        ref=f"'{sheets[j+1]}'!{col}{positions[0]}"
                        values.append((ref,total))
                    else:values.append(total)
            for k,(a,b) in enumerate(zip(totals,totals[5:])):
                values.append(None if a is None or b is None else (f'ROUND({chr(71+k)}{i}-{chr(76+k)}{i},6)',a-b))
            yield values
    def source(rows,j):
        for r in rows:
            group,status=assigned[j][r['id']]
            yield [r.get(k) for k in ('id','recipient','supplier','invoice','date','period','doc_type',*HEADS,'vendor_name','locator')]+[group,status,r.get('gross')]
    def checks():
        for j,side in enumerate(sides):
            c=controls[side]
            for k,h in enumerate((*HEADS,'rows')):
                v=c['count'] if k==5 else c['totals'][h]
                col='HIJKLA'[k]
                op='COUNTA' if k==5 else 'SUM'
                ref=f"'{sheets[j+1]}'!{col}6:{col}{c['count']+5}"
                n=6+j*6+k
                yield [sheets[j+1],h,v,(f'{op}({ref})',v),(f'ROUND(D{n}-C{n},6)',0),c['missing'].get(h,0)]
    src=['ID','Recipient','Supplier','Invoice','Date','Period','Type',*HEADS,'Vendor','Source','Group','Status','Gross']
    headings=[['Group','Status','Method','Reason','Book IDs','2B IDs']+[side+' '+h for side in ('Books','2B','Delta') for h in HEADS],src,src,['Source','Measure','Expected','Workbook','Residual','Missing']]
    targets={f'xl/worksheets/sheet{i}.xml' for i in range(1,5)}
    with ZipFile(template) as base, ZipFile(out,'w',ZIP_DEFLATED,compresslevel=1) as z:
        for name in base.namelist():
            if name not in targets:z.writestr(name,base.read(name))
        for j,rows in enumerate((review(),source(books,0),source(statement,1),checks())):
            name=f'xl/worksheets/sheet{j+1}.xml'
            before,after=base.read(name).decode().split('<sheetData>')
            after=after.split('</sheetData>')[1]
            last=(len(result['records']),len(books),len(statement),12)[j]+5
            area=f"A1:{ascii_uppercase[len(headings[j])-1]}{last}"
            before=re.sub('<dimension [^>]+/>',f'<dimension ref="{area}"/>',before)
            require(f'<dimension ref="{area}"/>' in before)
            with z.open(name,'w') as entry:
                def put(n,values,style=''):
                    cells=[]
                    for col,v in zip(ascii_uppercase,values,strict=False):
                        if v is None: continue
                        pos=f'<c r="{col}{n}"'
                        if isinstance(v,tuple):
                            formula,num=v
                            cells.append(f'{pos} s="2"><f>{formula}</f><v>{num}</v></c>')
                        elif isinstance(v,(Decimal,int)):
                            fmt=' s="2"' if isinstance(v,Decimal) else ''
                            cells.append(f'{pos}{fmt}><v>{v}</v></c>')
                        else:
                            cells.append(f'{pos}{style} t="inlineStr"><is><t xml:space="preserve">{text(v)}</t></is></c>')
                    entry.write((f'<row r="{n}">'+''.join(cells)+'</row>\n').encode())
                entry.write((before+'<sheetData>\n').encode())
                put(1,[result['headline']])
                put(5,headings[j],' s="1"')
                n=5
                for n,row in enumerate(rows,6): put(n,row)
                require(n-5==(len(result['records']),len(books),len(statement),12)[j])
                entry.write((f'</sheetData><autoFilter ref="A5:{ascii_uppercase[len(headings[j])-1]}{n}"/>'+after).encode())
    # Verify the complete compressed stream, then reopen the controls through a separate reader.
    with ZipFile(out) as verified:
        require(verified.testzip() is None)

    import openpyxl
    saved=openpyxl.load_workbook(out,read_only=True,data_only=True,keep_links=False)
    try:
        require(saved.sheetnames==sheets)
        values=list(saved['Controls'].iter_rows(min_row=6,values_only=True))
        require(len(values)==12)
        for j,r in enumerate(values):
            key=sides[j//6]
            h=(*HEADS,'rows')[j%6]
            expected=controls[key]['count'] if h=='rows' else controls[key]['totals'][h]
            require(r[1]==h and Decimal(str(r[2]))==expected==Decimal(str(r[3])) and r[4]==0)
    finally:saved.close()
