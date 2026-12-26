"""Artificial cases for workbook_reco.py. No client data. Checks initial caches without opening Excel."""
from datetime import datetime as DT
from pathlib import Path
from tempfile import TemporaryDirectory
import openpyxl
from validate_synthetic import gstin
from workbook_reco import Stop, run

ME, V = gstin('27'), [gstin(f'{i:02d}') for i in range(1, 25)]
RH = ['STATE NAME', 'GSTR3B Month', 'TYPE', 'Document Number', 'Document Type', 'Document Date', 'Vendor GSTIN', 'Reference', 'GSTR 2B PERIOD', 'Taxable Value', 'IGST', 'CGST', 'SGST']
TH = ['Company GSTIN', 'Tax Period', 'Doc Type', 'Doc No', 'Doc Date', 'Supplier GSTIN', 'Reverse Charge', 'Taxable Value', 'IGST', 'CGST', 'SGST',
      'Is Amendment', 'Taxable Value (Net)', 'IGST (Net)', 'CGST (Net)', 'SGST (Net)']


def book(folder, name, reg, old, new, th=TH):
    wb = openpyxl.Workbook(); w = wb.active; w.title = 'ITCR'
    for c, h in enumerate(RH, 1): w.cell(3, c, h)
    for i, (v, inv, d, tx, ig, *o) in enumerate(reg):
        o = o[0] if o else {}
        for c, x in enumerate(['State', '01 APR 2023', o.get('type', 'ITC'), 9000 + i, o.get('dt', 'KR'), d, v, inv, o.get('per'), tx, ig, o.get('cs', 0), o.get('cs', 0)], 1): w.cell(4 + i, c, x)
    w.cell(3, len(RH) + 1, 'Old lookup'); w.cell(4, len(RH) + 1, '#REF!')  # an error already in the source must not stop the run
    for n, rows, h in (('2B_22-23', old, 3), ('2B_23-24', new, 1)):
        w = wb.create_sheet(n)
        for c, t in enumerate(th, 1): w.cell(h, c, t)
        for i, (v, inv, d, tx, ig, *o) in enumerate(rows):
            o = o[0] if o else {}  # gross is deliberately wrong: only net may be used
            for c, x in enumerate([o.get('me', ME), o.get('per', DT(d.year, d.month, 1)), 'Invoice', inv, d, v, o.get('rc', 'No'), 1, 1, 1, 1, o.get('am', 'No'), tx, ig, o.get('cs', 0), o.get('cs', 0)], 1): w.cell(h + 1 + i, c, x)
    p = Path(folder) / name; wb.save(p); return p


def stops(text, folder, name, *a, **k):
    p = book(folder, name, *a, **k)
    try: run(p, Path(folder) / ('out_' + name), 'ITCR', ['2B_22-23', '2B_23-24'])
    except Stop as e: assert text in str(e), e
    else: raise AssertionError('should have stopped: ' + text)
    assert not (Path(folder) / ('out_' + name)).exists()


def main():
    a, b, c = DT(2023, 2, 10), DT(2023, 6, 10), DT(2023, 7, 15)
    reg = [(V[0], 'INV-1', b, 1000, 180), (V[1], 'INV-2', b, 600, 108), (V[1], 'INV-2', b, 400, 72),          # exact, clubbed
           (V[2], 'INV-3', a, 1000, 180), (V[3], 'INV-4', a, 1000, 180),                                       # old year, both years
           (V[4], 'INV-5', b, 1000, 150), (V[5], 'ABC/77', b, 1000, 180), (V[6], 'INV-7', b, 1000, 180),       # GST, number, date
           (V[7], 'INV-8', b, 1100, 180), (V[8], 'INV-9', b, 1000, 180), (V[8], 'INV-9', c, 1000, -180), (V[8], 'INV-9R', c, 1000, 180),  # taxable, rebooked
           (V[9], 'INV-10', b, 1000, 180), (V[9], 'INV-10', b, 1000, -180), (V[10], 'INV-11', b, 1000, -180),  # nil entry, reversal only
           (V[11], 'INV-12', b, 1000, 180), (V[12], 'RC-1', b, 1000, 180, {'type': 'RCM'}),                    # not in 2B, RCM
           (V[13], '7', a, 1000, 180), (V[13], '7', b, 2000, 360),                                             # number reused in two years
           (V[14], 'XX', b, 1000, 180), (V[15], 'QQ-5', b, 1000, 180, {'per': '03 June 2023'}),                # competing, amount + 2B month
           (V[18], 'CG-1', b, 1000, 0, {'cs': 93}), (V[19], 'BIG-1', b, 10000, 1800), (V[20], 'AC-1', b, 100, 18, {'per': 'Accounting correction entry'}),
           (V[21], 'CM-1', b, 100, -18, {'dt': 'KG'})]
    old = [(V[2], 'INV-3', a, 1000, 180), (V[3], 'INV-4', a, 1010, 100, {'am': 'Yes (Original)'}), (V[13], '7', a, 1000, 180), (V[16], 'Z-1', a, 500, 90, {'rc': 'Yes'})]
    new = [(V[0], 'INV-1', b, 1000, 180), (V[1], 'INV-2', b, 1000, 180), (V[3], 'INV-4', a, -10, 80, {'am': 'Yes (Revised)', 'per': DT(2023, 5, 1)}),
           (V[4], 'INV-5', b, 1000, 180), (V[5], 'ZED-901', b, 1000, 180), (V[6], 'INV-7', c, 1000, 180), (V[7], 'INV-8', b, 1000, 180), (V[8], 'INV-9', b, 1000, 180),
           (V[10], 'INV-11', b, 1000, 180), (V[13], '7', b, 2000, 360), (V[14], 'P-31', b, 1000, 180), (V[14], 'P-62', b, 1000, 180), (V[15], 'KK/88', DT(2023, 6, 2), 1000, 180), (V[17], 'N-1', b, 700, 126),
           (V[18], 'CG-1', b, 1000, 0, {'cs': 90}), (V[19], 'BIG-1', b, 10000, 1200), (V[9], 'INV-10', b, 1000, 180)]
    with TemporaryDirectory() as f:
        # The reused number is separated by date; the competing pair must stay open.
        p = book(f, 'a.xlsx', reg, old, new)
        import sys,subprocess,hashlib
        original=hashlib.sha256(p.read_bytes()).digest()
        subprocess.run([sys.executable,'-I','-B',Path(__file__).with_name('workbook_reco.py'),'--workbook',p,'--two-b','2B_22-23','2B_23-24','--output',Path(f)/'o.xlsx'],check=True)
        assert hashlib.sha256(p.read_bytes()).digest()==original
        wb = openpyxl.load_workbook(Path(f) / 'o.xlsx', data_only=True)
        def cols(n, h):
            w = wb[n]; at = {x.value: x.column for x in w[h]}
            return [[w.cell(r, at[t]).value or '' for t in ('Remarks', 'Match No', 'Entry Type')] for r in range(h + 1, w.max_row + 1)]
        M, S = 'Matched', 'Single'
        want = [[M, 'Matched-2', S], [M, 'Matched-2', 'Club 1 of 2'], [M, 'Matched-2', 'Club 2 of 2'], [M, 'Matched-1', S], [M, 'Matched-3', S],
                ['GST amount differs', 'Minor Mismatch', S], ['Matched - invoice no. differs', 'Matched-2', S], ['Matched - date differs', 'Matched-2', S],
                ['Matched - taxable value differs', 'Matched-2', S]] + [[M, 'Matched-2', f'Club {i} of 3'] for i in (1, 2, 3)] + \
               [['Reversal entry', 'Accounting Correction Entry', '']] * 3 + [['Not in 2B', '', ''], ['RCM', '', ''], [M, 'Matched-1', S], [M, 'Matched-2', S],
                ['More than one possible match', '', ''], ['Matched - invoice no. and date differ', 'Matched-2', S],
                ['GST amount differs', 'Matched-4', S], ['GST amount differs', 'Mismatch', S], ['Not in 2B', 'Accounting Correction Entry', ''], ['Not in 2B', 'Accounting Correction Entry', '']]
        got = cols('ITCR', 3)
        for i, (g, w) in enumerate(zip(got, want), 4): assert g == w, (i, g, w)
        assert len(got) == len(want)
        assert [x[0] for x in cols('2B_22-23', 3)] == [M, M, M, 'RCM']
        assert [x[0] for x in cols('2B_23-24', 1)] == [M, M, M, 'GST amount differs', 'Matched - invoice no. differs', 'Matched - date differs', 'Matched - taxable value differs', M,
                                                       'Reversed in ITCR', M, 'More than one possible match', 'More than one possible match', 'Matched - invoice no. and date differ', 'Not in ITCR', 'GST amount differs', 'GST amount differs', 'Reversed in ITCR']
        one = [(V[0], 'INV-1', b, 1000, 180)]
        stops('header row not found', f, 'b.xlsx', one, one, one, th=[t.replace(' (Net)', '') if 'IGST' in t else t for t in TH])
        stops('more than one company GSTIN', f, 'c.xlsx', one, one, one + [(V[1], 'X', b, 1, 1, {'me': gstin('08')})])
        stops('not a number', f, 'd.xlsx', [(V[0], 'INV-1', b, 1000, '180 ')], one, one)
    print('Simple workbook reco cases passed.')


if __name__ == '__main__':
    main()
