"""Simple 2B reco inside a copy of one workbook: one ITC register sheet against one or more 2B sheets.

Uses the (Net) columns of 2B only. Source cells are never changed; columns are added to the right.
Rules and layout: references/simple-workbook-reco.md
"""
import io, re, sys
from collections import Counter, defaultdict
from copy import copy
from datetime import date, datetime
from pathlib import Path
sys.dont_write_bytecode=True
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import column_index_from_string as CI, get_column_letter as CL

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_io
from numbered_reco import similar

WIDE = 100  # comparison window for finding a link; acceptance still uses --limit
ERRORS = ('#REF!', '#N/A', '#VALUE!', '#DIV/0!', '#NAME?', '#NUM!', '#NULL!')
CORRECTION = 'Accounting Correction Entry'
MONTHS = {m: i for i, m in enumerate('jan feb mar apr may jun jul aug sep oct nov dec'.split(), 1)}
REG = dict(supplier=['Vendor GSTIN', 'Supplier GSTIN'], inv=['Reference', 'Invoice No', 'Invoice Number'],
           date=['Document Date', 'Invoice Date'], taxable=['Taxable Value'], igst=['IGST'], cgst=['CGST'], sgst=['SGST'])
REG_OPT = dict(recipient=['Company GSTIN', 'My GSTIN'], state=['STATE NAME', 'State'], type=['TYPE', 'Category'],
               doc=['Document Number', 'Voucher No'], doctype=['Document Type'], month=['GSTR3B Month', '3B Claim Month'], period=['GSTR 2B PERIOD'])
TWOB = dict(recipient=['Company GSTIN', 'My GSTIN'], supplier=['Supplier GSTIN', 'Vendor GSTIN'], inv=['Doc No', 'Invoice No'],
            date=['Doc Date', 'Invoice Date'], period=['Tax Period'], taxable=['Taxable Value (Net)'], igst=['IGST (Net)'],
            cgst=['CGST (Net)'], sgst=['SGST (Net)'])
TWOB_OPT = dict(doctype=['Doc Type'], rcm=['Reverse Charge'], amend=['Is Amendment'], amend_id=['Amendment ID'], cess=['Cess (Net)'])
AM = ('taxable', 'igst', 'cgst', 'sgst')
LABELS = ['Matched', 'Matched - date differs', 'Matched - taxable value differs', 'Matched - invoice no. differs',
          'Matched - invoice no. and date differ', 'GST amount differs', 'More than one possible match', 'Not in 2B',
          'Not in ITCR', 'Reversal entry', 'Reversed in ITCR']
AMT = ['Taxable Value', 'IGST', 'CGST', 'SGST', 'Total GST']
TAIL = ['Taxable Difference', 'IGST Difference', 'CGST Difference', 'SGST Difference', 'Total GST Difference', 'Remarks', 'Match No', 'Entry Type']
WIDTH = [9, 22, 24, 17, 24, 18, 15, 15, 15, 16, 18, 16, 16, 16, 21, 38, 28, 16]
ID, MO, A0, D0, REM, MNO, ENT, N = 0, 4, 5, 10, 15, 16, 17, 18
NUM = '_ * #,##0.00_ ;_ * \\-#,##0.00_ ;_ * "-"??_ ;_ @_ '


class Stop(Exception):
    pass


key = lambda s: re.sub(r'[^A-Z0-9]', '', str('' if s is None else s).upper())
yes = lambda v: v is True or bool(re.match(r'(YES|Y|TRUE)\b', str(v).strip().upper()))  # also 'Yes (Original)', 'Yes (Revised)'
fy = lambda d: d.year - (d.month < 4)
uniq = lambda v: list(dict.fromkeys(v))



def ym(v):
    if isinstance(v, (datetime, date)): return v.year, v.month
    m = re.search(r"([A-Za-z]{3})[A-Za-z]*[\s'-]*(\d{4})", str(v or ''))
    return (int(m[2]), MONTHS[m[1].lower()]) if m and m[1].lower() in MONTHS else None


def columns(ws, need, opt, override=None):
    """Find the header row and columns by name. An unclear header stops the run."""
    override = override or {}
    for r in range(1, 11):
        cells = [(c.column, str(c.value).strip()) for c in ws[r] if c.value is not None]
        out, missing = {}, []
        for f, names in {**need, **opt}.items():
            if f in override:
                out[f] = CI(override[f]); continue
            hit = [c for c, h in cells if h in names] or [c for c, h in cells if key(h) in map(key, names)]
            if len(hit) > 1 and not missing: out[f] = hit
            elif hit: out[f] = hit[0]
            elif f in need: missing.append(names[0])
        if not missing:
            for f, c in out.items():
                if isinstance(c, list): raise Stop(f"{ws.title}: more than one column fits '{f}' ({', '.join(map(CL, c))}). Use --map {f}=<column>.")
            return r, out
    raise Stop(f'{ws.title}: header row not found in the first 10 rows. Needed: ' + ', '.join(n[0] for n in need.values()))


def amount(v, f, where):
    if v is None or v == '':
        raise Stop("Missing amount")
    if isinstance(v, bool) or not isinstance(v, (int, float)): raise Stop(f'{where}: amount is not a number ({v!r}).')
    local_io.require(abs(v)<1e12 and round(float(v),2)==v)
    return round(float(v), 2)


def read(ws, wf, h, col, twob):
    rows = []
    for r in range(h + 1, ws.max_row + 1):
        if all(ws.cell(r, c).value in (None, '') for c in col.values()): continue
        x = {f: ws.cell(r, c).value for f, c in col.items()}
        x['r'], x['s'] = r, ws.title
        x['a'] = [amount(x[f], wf.cell(r, col[f]).value, f'{ws.title}!{CL(col[f])}{r}') for f in AM]
        x['supplier'] = str(x['supplier'] or '').strip().upper()
        x['recipient'] = str(x.get('recipient') or '').strip().upper()
        if twob or x.get('kind', 'ITC') == 'ITC':
            if not isinstance(x['date'], (datetime, date)): x['date'] = None
        if twob:
            if x['date'] is None: raise Stop(f'{ws.title} row {r}: document date is not a date.')
            if 'credit' in str(x.get('doctype') or '').lower() and sum(x['a'][1:]) > 0 and not yes(x.get('amend')):
                raise Stop(f'{ws.title} row {r}: credit note has a positive net amount. Confirm the sign first.')
        rows.append(x)
    return rows


def books(L):
    """Signed register total. Taxable value follows the sign of the tax, as reversals are often shown positive."""
    s = [0.0] * 4
    for b in L:
        a = b['a']; t = round(sum(a[1:]), 2)
        s[0] += a[0] if t == 0 else abs(a[0]) * (1 if t > 0 else -1)
        for i in (1, 2, 3): s[i] += a[i]
    return [round(x, 2) for x in s]


total = lambda M: [round(sum(t['a'][i] for t in M), 2) for i in range(4)]


def diff(x, y):
    d = [round(p - q, 2) for p, q in zip(x, y)]
    return d + [round(sum(d[1:]), 2)]


heads = lambda x, y: all((abs(p) > .005) == (abs(q) > .005) and p * q >= 0 for p, q in zip(x[1:], y[1:]))


def serial(s):
    s = re.sub(r'(?:20)?(\d\d)-(?:20)?(\d\d)$', lambda m: '' if int(m[2]) == int(m[1]) + 1 else m[0], str(s))
    r = re.findall(r'\d+', s)
    return r[-1].lstrip('0') if r else None


alike = lambda a, b: bool(similar(str(a), str(b)) or (serial(a) and serial(a) == serial(b)))


def match(B, T, limit=5, itc='ITC'):
    """Return links, open register groups, doubtful row ids and split candidates. One link is one invoice."""
    ok = lambda d: max(map(abs, d[1:])) <= limit
    G, TT = defaultdict(list), defaultdict(list)
    multi = len({t['recipient'] for t in T}) > 1
    rec = lambda x: x['recipient'] if multi else ''
    for b in B:
        if b['kind'] == itc: G[rec(b), b['supplier'], key(b['inv'])].append(b)
    for t in T: TT[rec(t), t['supplier'], key(t['inv'])].append(t)
    # Reversed and rebooked under the same number with a CR prefix or an R / C suffix
    for k in list(G):
        for base in {re.sub(r'^CR', '', k[2]), re.sub(r'[RC]$', '', k[2])} - {k[2], ''}:
            k0 = (*k[:2], base)
            if k0 in G and k0 in TT and not ok(diff(books(G[k0]), total(TT[k0]))) and ok(diff(books(G[k0] + G[k]), total(TT[k0]))):
                G[k0] = G[k0] + G.pop(k); break
    links, un, used, doubt = [], [], set(), set()

    def link(L, M, number):
        d = {b['date'] for b in L}; same = bool(d & {t['date'] for t in M}) if len(d) > 1 else d <= {t['date'] for t in M}
        links.append(dict(B=L, T=M, number=number, date=same)); used.update(id(t) for t in M)

    for k, L in G.items():
        M = TT.get(k) if k[1] and k[2] else None
        if not M: un.append(L); continue
        docs = defaultdict(list)  # an amended document is its original and revised rows, joined by Amendment ID
        for t in M: docs[str(t.get('amend_id') or 'amended') if yes(t.get('amend')) else id(t)].append(t)
        docs = list(docs.values())
        if len(docs) == 1: parts = [(L, M)]
        else:  # number reused: separate by date, else invoice year
            for f in (lambda x: x['date'], lambda x: x['date'] and fy(x['date'])):
                have = [{f(t) for t in d} for d in docs]; every = set().union(*have)
                if sum(map(len, have)) == len(every) and {f(b) for b in L} <= every:
                    parts = [([b for b in L if f(b) in h], d) for h, d in zip(have, docs)]; break
            else:
                un.append(L); doubt.update(id(x) for x in L + M); continue
        for L, M in parts:
            if not L: continue
            kg = [b for b in L if str(b.get('doctype') or '').strip().upper() == 'KG']; rest = [b for b in L if b not in kg]
            if not ok(diff(books(L), total(M))) and kg and rest and ok(diff(books(rest), total(M))): un.append(kg); L = rest
            if heads(books(L), total(M)): link(L, M, True)
            else: un.append(L)

    gap = lambda L, t: max(map(abs, diff(books(L), total([t]))))
    day = lambda L, t: L[0]['date'] == t['date']
    year = lambda L, t: bool(L[0]['date']) and fy(L[0]['date']) == fy(t['date'])
    tiers = [lambda L, t: day(L, t) and alike(L[0]['inv'], t['inv']),
             lambda L, t: day(L, t) and gap(L, t) <= WIDE,
             lambda L, t: year(L, t) and alike(L[0]['inv'], t['inv']) and gap(L, t) <= WIDE,
             lambda L, t: year(L, t) and gap(L, t) <= limit and ym(L[0].get('period')) is not None and ym(L[0].get('period')) == ym(t['period'])]

    by = defaultdict(list)
    for t in T: by[rec(t), t['supplier']].append(t)
    free = lambda L: [t for t in by[rec(L[0]), L[0]['supplier']] if id(t) not in used and id(t) not in doubt and heads(books(L), total([t]))] \
        if L[0]['supplier'] and not any(id(b) in doubt for b in L) else []
    for f in tiers:
        c = [[t for t in free(L) if f(L, t)] for L in un]; n = Counter(id(t) for v in c for t in v); keep = []
        for L, v in zip(un, c):
            if len(v) == 1 and n[id(v[0])] == 1: link(L, v, False)
            else: keep.append(L)
        un = keep
    for L in un:
        for t in free(L):
            if any(f(L, t) for f in tiers): doubt.update(id(x) for x in L + [t])
    split = []  # Unverified combinations are neither allocated nor logged.
    links.sort(key=lambda l: min(b['r'] for b in l['B']))
    return links, un, doubt, split


def open_remarks(B, T, links, un, doubt, itc='ITC'):
    out = {}; opened = [t for t in T if not any(t is x for l in links for x in l['T'])]
    for b in B:
        if b['kind'] != itc: out['B', b['r']] = str(b['kind'])
    for t in opened:
        out[t['s'], t['r']] = 'More than one possible match' if id(t) in doubt else 'RCM' if yes(t.get('rcm')) else 'Not in ITCR'
    for L in un:
        s = books(L); label = 'Not in 2B'
        if any(id(b) in doubt for b in L): label = 'More than one possible match'
        elif len(L) > 1 and max(map(abs, s[1:])) < .01:
            label = 'Reversal entry'  # booked and fully reversed; its 2B invoice stays unclaimed
            for t in opened:
                if id(t) not in doubt and (not L[0]['recipient'] or t['recipient']==L[0]['recipient']) and t['supplier'] == L[0]['supplier'] and key(t['inv']) == key(L[0]['inv']): out[t['s'], t['r']] = 'Reversed in ITCR'
        for t in opened:
            if id(t) not in doubt and (not L[0]['recipient'] or t['recipient']==L[0]['recipient']) and t['supplier'] == L[0]['supplier'] and key(t['inv']) == key(L[0]['inv']) and sum(s[1:]) * sum(t['a'][1:]) < 0:
                label = 'Reversal entry'
                if max(map(abs, [p + q for p, q in zip(s[1:], t['a'][1:])])) <= .01: out[t['s'], t['r']] = 'Reversed in ITCR'
        for b in L: out['B', b['r']] = label; b['negative'] = sum(s[1:]) < 0
    return out


def correction(b, note):
    """Open register line that is a reversal, or that the register itself marks as an accounting correction."""
    return note == 'Reversal entry' or (note == 'Not in 2B' and (b.get('negative') or key(b.get('period')).startswith('ACCOUNTINGCORRECTION')))


def near(n):
    """Match No for invoices where every tax head is within the limit and only the total GST is over it."""
    return f'Matched-{n + (2 if n > 1 else 1)}'


def join(v, f=str):
    v = uniq(v)
    return v[0] if len(v) == 1 else ', '.join(f(x) for x in v)


dmy = lambda d: d.strftime('%d-%m-%Y') if d else ''
mon = lambda d: d.strftime('%b-%Y') if isinstance(d, (datetime, date)) else str(d)


def style(x, s, nf, fill=None):
    x.font, x.border, x.alignment, x.protection = copy(s.font), copy(s.border), copy(s.alignment), copy(s.protection)
    x.number_format = nf; x.fill = fill or copy(s.fill)


def write(wb, reg, tabs, B, T, links, notes, limit, start, minor):
    q = lambda n: "'" + n.replace("'", "''") + "'!"
    info = {}
    for name, h, col in [reg] + tabs:
        ws = wb[name]; rows = [x['r'] for x in (B if name == reg[0] else T) if x['s'] == name]
        last = max(c.column for c in ws[h] if c.value is not None); c0 = CI(start[name]) if name in start else last + 1
        local_io.require(c0 > last)
        end = ws.max_row
        for r in range(1, end + 1):
            for c in range(c0, c0 + N):
                if ws.cell(r, c).value is not None: raise Stop(f'{name}!{CL(c)}{r} is not empty. The new columns need a free area.')
        info[name] = dict(ws=ws, h=h, a=h + 1, z=max(rows), c0=c0, col=col, rows=rows, src=last)
    R = info[reg[0]]
    rg = lambda k, c: f"{q(k['ws'].title)}${c}${k['a']}:${c}${k['z']}"
    at = lambda k, i: CL(k['c0'] + i); hd = lambda k: [CL(k['col'][f]) for f in AM]
    twob = [info[t[0]] for t in tabs]; lim, small = "'Reco Summary'!$C$3", "'Reco Summary'!$C$4"
    reg_tax = '+'.join('{%d}' % i for i in (1, 2, 3))
    reg_rng = [rg(R, c) for c in hd(R)]; rt = '(' + reg_tax.format(*reg_rng) + ')'
    group_tax = lambda i: f"SUMPRODUCT(({rg(R, at(R, ID))}={i})*(ABS({reg_rng[0]})*SIGN({rt})+{reg_rng[0]}*({rt}=0)))"
    head1 = ['Reco ID', 'Matched With 2B', '2B Invoice No', '2B Invoice Date', '2B Month'] + ['2B ' + x for x in AMT] + TAIL
    head2 = ['Reco ID', 'ITCR Invoice No', 'ITCR Invoice Date', 'ITCR Document No', 'GSTR3B Month'] + ['ITCR ' + x for x in AMT] + TAIL
    byrow = {(x['s'], x['r']): x for x in B + T}; rowB, rowT = {}, {}
    order = [t[0] for t in tabs]
    for n, l in enumerate(links, 1):
        i = f'R{n:04d}'; b, t = l['B'], l['T']; sheets = [s for s in order if any(x['s'] == s for x in t)]
        base = {(1, 1): 'Matched', (1, 0): 'Matched - date differs', (0, 1): 'Matched - invoice no. differs',
                (0, 0): 'Matched - invoice no. and date differ'}[int(l['number']), int(l['date'])]
        tag = order.index(sheets[0]) + 1 if len(sheets) == 1 else len(order) + 1
        for x in b: rowB[x['r']] = (base, tag, [i, ' + '.join(sheets), join(y['inv'] for y in t), join((y['date'] for y in t), dmy), join((y['period'] for y in t), mon)])
        for x in t: rowT[x['s'], x['r']] = [i, join(str(y['inv']).strip() for y in b), join((y['date'] for y in b), dmy), join(y.get('doc') for y in b), join(y.get('month') for y in b)]
    orange, blue = PatternFill('solid', fgColor='F8CBAD'), PatternFill('solid', fgColor='BDD7EE')
    for k in info.values():
        ws, c0, isreg = k['ws'], k['c0'], k is R; me = lambda c: f"${c}${k['a']}:${c}${k['z']}"
        ref = ws.cell(k['h'], k['src']); L = lambda i: CL(c0 + i)
        for i, t in enumerate(head1 if isreg else head2):
            x = ws.cell(k['h'], c0 + i, t); style(x, ref, 'General', orange if 1 <= i < D0 else blue if D0 <= i < REM else None)
            if 1 <= i < REM: f = copy(x.font); x.font = Font(name=f.name, sz=f.sz, b=f.b, color='000000')
            ws.column_dimensions[L(i)].width = WIDTH[i]
        for r in k['rows']:
            m = rowB.get(r) if isreg else rowT.get((ws.title, r)); i = f'${L(ID)}{r}'
            put = lambda j, v: ws.cell(r, c0 + j, v)
            for j, v in enumerate(m[2] if isreg and m else m or []): put(j, v)
            earlier = '' if isreg else ''.join(f'COUNTIF({rg(o, at(o, ID))},{i})+' for o in twob[:twob.index(k)])
            first = f"{earlier}COUNTIF(${L(ID)}${k['a']}:{i},{i})=1"
            own = hd(k); t = '(' + '+'.join(f'N(${c}{r})' for c in own[1:]) + ')'
            for j in range(4):
                two = '+'.join(f'SUMIFS({rg(o, hd(o)[j])},{rg(o, at(o, ID))},{i})' for o in twob)
                one = group_tax(i) if j == 0 else f'SUMIFS({reg_rng[j]},{rg(R, at(R, ID))},{i})'
                g = L(A0 + j) + str(r)
                put(A0 + j, f'=IF({i}="","",IF({first},{two if isreg else one},""))')
                alone = (f'IF({t}=0,N(${own[0]}{r}),ABS(${own[0]}{r})*SIGN({t}))' if j == 0 else f'N(${own[j]}{r})') if isreg else f'-N(${own[j]}{r})'
                both = f'{one}-{g}' if isreg else f'{g}-({two})'
                put(D0 + j, f'=IF({i}="",ROUND({alone},2),IF({g}="","",ROUND({both},2)))')
            for z in (A0, D0): put(z + 4, f'=IF(COUNT({L(z+1)}{r}:{L(z+3)}{r})=3,ROUND(SUM({L(z+1)}{r}:{L(z+3)}{r}),2),"")')
            rid = rg(R, at(R, ID)); idx = lambda j: f'=IF({i}="","",INDEX({rg(R, at(R, j))},MATCH({i},{rid},0)))'
            if not m:
                put(REM, notes['B' if isreg else ws.title, r])
                put(MNO, CORRECTION if isreg and correction(byrow[ws.title, r], notes['B', r]) else '=""'); put(ENT, '=""')
            elif isreg:
                mt = f'MATCH({i},{me(L(ID))},0)'; blk = f"INDEX(${L(D0+1)}${k['a']}:${L(D0+4)}${k['z']},{mt},0)"
                good = f'"{m[0]}"' if m[0] != 'Matched' else f'IF(ABS(INDEX({me(L(D0))},{mt}))>{lim},"Matched - taxable value differs","Matched")'
                put(REM, f'=IF(MAX(MAX({blk}),-MIN({blk}))>{lim},"GST amount differs",{good})')
                top = lambda i, j: f"INDEX(${L(D0+i)}${k['a']}:${L(D0+j)}${k['z']},{mt},0)"; most = lambda b_: f'MAX(MAX({b_}),-MIN({b_}))'
                put(MNO, f'=IF(${L(REM)}{r}<>"GST amount differs","Matched-{m[1]}",IF({most(top(1, 3))}<={lim},"{near(len(twob))}",IF({most(top(1, 4))}<={small},"Minor Mismatch","Mismatch")))')
                n = f'COUNTIF({me(L(ID))},{i})'; put(ENT, f"=IF({n}=1,\"Single\",\"Club \"&COUNTIF(${L(ID)}${k['a']}:{i},{i})&\" of \"&{n})")
            else:
                put(REM, idx(REM)); put(MNO, idx(MNO)); n = f'COUNTIF({rid},{i})'; put(ENT, f'=IF({n}=1,"Single","Club of "&{n})')
            for j in range(N):
                x = ws.cell(r, c0 + j); fld = 'taxable' if A0 <= j < REM else 'date' if isinstance(x.value, datetime) else 'inv'
                nf = NUM if A0 <= j < REM else ('mmm-yyyy' if j == MO else 'dd-mm-yyyy') if fld == 'date' else '0' if isinstance(x.value, int) else 'General'
                style(x, ws.cell(r, k['col'][fld]), nf)
                if j >= REM: x.alignment = Alignment(horizontal='left', vertical=x.alignment.vertical)
        if k['h'] > 1:  # filtered totals, only where the row above the header is free
            for c in [k['col'][f] for f in AM] + list(range(c0 + A0, c0 + REM)):
                x = ws.cell(k['h'] - 1, c)
                if x.value is None and not isinstance(x,openpyxl.cell.cell.MergedCell): x.value = f"=SUBTOTAL(9,{CL(c)}{k['a']}:{CL(c)}{k['z']})"; x.number_format = NUM; x.font = copy(ws.cell(k['h'], k['src']).font); x.font = Font(name=x.font.name, sz=x.font.sz, b=True); x.alignment = Alignment(shrink_to_fit=True)
        ws.auto_filter.ref = f"A{k['h']}:{L(N-1)}{k['z']}"
    summary(wb, R, twob, rg, at, hd, B, limit, minor)
    return info


def summary(wb, R, twob, rg, at, hd, B, limit, minor):
    ws = wb.create_sheet('Reco Summary'); names = [k['ws'].title for k in twob]
    ws['A1'] = '2B Reco Summary'; ws['A3'] = 'GST and taxable difference allowed (INR)'; ws['C3'] = limit
    ws['A4'] = 'Minor Mismatch up to (INR)'; ws['C4'] = minor
    H = ['ITCR lines', 'ITCR invoices', 'ITCR GST'] + [x for n in names for x in (f'{n} documents', f'{n} GST (Net)')]
    kinds = uniq(['RCM'] + [str(b['kind']) for b in B if b['kind'] != 'ITC']); w = 4 + 2 * len(names); s_ = Side(style='thin', color='BFBFBF')

    def table(r0, title, labels, j, extra):
        heads_ = [title] + H + extra
        for c, t in enumerate(heads_, 1): ws.cell(r0, c, t)
        z = rg(R, at(R, j)); e = r0 + len(labels) + 1
        for r, t in enumerate(labels, r0 + 1):
            ws.cell(r, 1, t); ws.cell(r, 2, f'=COUNTIFS({z},$A{r})'); ws.cell(r, 3, f'=COUNTIFS({z},$A{r},{rg(R, at(R, A0+4))},">-1E+15")')
            ws.cell(r, 4, '=ROUND(' + '+'.join(f'SUMIFS({rg(R, c)},{z},$A{r})' for c in hd(R)[1:]) + ',2)')
            for n, k in enumerate(twob):
                y = rg(k, at(k, j)); ws.cell(r, 5 + 2*n, f'=COUNTIFS({y},$A{r})'); ws.cell(r, 6 + 2*n, '=' + '+'.join(f'SUMIFS({rg(k, c)},{y},$A{r})' for c in hd(k)[1:]))
            if extra: ws.cell(r, w + 1, f'=ROUND(D{r}-' + '-'.join(f'{CL(6+2*n)}{r}' for n in range(len(twob))) + ',2)')
        ws.cell(e, 1, 'Total')
        for c in range(2, len(heads_) + 1): ws.cell(e, c, f'=SUM({CL(c)}{r0+1}:{CL(c)}{e-1})')
        if not extra:
            ws.cell(e + 1, 1, 'Total as per source sheet'); ws.cell(e + 1, 2, len(R['rows'])); ws.cell(e + 1, 4, '=' + '+'.join(f'SUM({rg(R, c)})' for c in hd(R)[1:]))
            for n, k in enumerate(twob): ws.cell(e + 1, 5 + 2*n, len(k['rows'])); ws.cell(e + 1, 6 + 2*n, '=' + '+'.join(f'SUM({rg(k, c)})' for c in hd(k)[1:]))
        for row in ws.iter_rows(min_row=r0, max_row=e + (not extra), max_col=len(heads_)):
            for x in row:
                x.font = Font(name='Calibri', sz=10, b=x.row == e); x.border = Border(s_, s_, s_, s_)
                if x.column >= 4 and (x.column % 2 == 0 or x.column == w + 1): x.number_format = NUM
                if x.row == r0: x.fill = PatternFill('solid', fgColor='0070C0'); x.font = Font(name='Calibri', sz=10, b=True, color='FFFFFF'); x.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        return e

    e = table(5, 'Remarks', LABELS + kinds, REM, [])
    k = len(names); tags = [f'Matched-{i}' for i in range(1, k + (2 if k > 1 else 1))] + [near(k), 'Minor Mismatch', 'Mismatch', CORRECTION]
    f = table(e + 4, 'Match No (filter this in both sheets)', tags, MNO, ['Difference (ITCR less 2B)'])
    text = [''.join(f'Matched-{i} = {n}.  ' for i, n in enumerate(names, 1)) + (f'Matched-{k+1} = invoice is in more than one 2B sheet, so add those sheets.  ' if k > 1 else '') + f'{near(k)} = each tax head is within the limit, only the total GST is over it.',
            'Minor Mismatch = invoice found, but a tax head differs by more than the limit. Mismatch = the difference is above the minor amount. Accounting Correction Entry = reversal or correction in ITCR with no 2B invoice against it.',
            'Club 1 of 4 = four ITCR lines were booked against one 2B invoice. The full 2B amount is on line 1; the other lines are blank so it is not counted again.',
            'Not in ITCR means not in the register given here. An older 2B invoice may be in an earlier register.']
    for i, t in enumerate(text): ws.cell(f + 2 + i, 1, t)
    for a in ('A1', 'A3', 'C3', 'A4', 'C4'): ws[a].font = Font(name='Calibri', sz=10, b=a == 'A1', color='0000FF' if a[0] == 'C' else '000000')
    for r in range(f + 2, f + 2 + len(text)): ws.cell(r, 1).font = Font(name='Calibri', sz=10)
    ws.column_dimensions['A'].width = 40
    for c in range(2, w + 2): ws.column_dimensions[CL(c)].width = 18 if c % 2 == 0 and c > 2 or c > w else 14
    ws.sheet_view.showGridLines = False


def calculated(wb,info,B,T,links,limit,minor):
    """Independent initial results for generated formulas. No formula interpreter."""
    caches={name:{} for name in wb.sheetnames}
    names=list(info)
    def store(name,r,j,v):
        cell=info[name]['ws'].cell(r,info[name]['c0']+j)
        if cell.data_type=='f':caches[name][cell.coordinate]=v
    def value(name,r,col):
        cell=wb[name].cell(r,col)
        return caches[name][cell.coordinate] if cell.data_type=='f' else cell.value
    def vector(a):return a+[round(sum(a[1:]),2)]
    paired=set()
    groups=defaultdict(lambda:[0,0,0])
    for link in links:
        b=sorted(link['B'],key=lambda x:x['r'])
        t=sorted(link['T'],key=lambda x:(names.index(x['s']),x['r']))
        book=books(b);two=total(t);delta=diff(book,two)
        largest=max(map(abs,delta[1:]))
        label={(True,True):'Matched',(False,True):'Matched - invoice no. differs',
               (True,False):'Matched - date differs',(False,False):'Matched - invoice no. and date differ'}[link['number'],link['date']]
        tabs={x['s'] for x in t}
        tag='Matched-'+str(len(names) if len(tabs)>1 else names.index(t[0]['s']))
        if largest>limit:
            label='GST amount differs'
            tag=near(len(names)-1) if max(map(abs,delta[1:4]))<=limit else 'Minor Mismatch' if largest<=minor else 'Mismatch'
        elif label=='Matched' and abs(delta[0])>limit:label='Matched - taxable value differs'
        for rows,other in ((b,two),(t,book)):
            for i,x in enumerate(rows):
                name,r=x['s'],x['r']
                paired.add((name,r))
                for start,vals in ((A0,vector(other)),(D0,delta)):
                    for j,v in enumerate(vals):store(name,r,start+j,'' if i else v)
                store(name,r,REM,label)
                store(name,r,MNO,tag)
                entry='Single' if len(b)==1 else (f'Club {i+1} of {len(b)}' if rows is b else f'Club of {len(b)}')
                store(name,r,ENT,entry)
    for x in B+T:
        name,r=x['s'],x['r']
        k=info[name]
        if (name,r) not in paired:
            own=books([x]) if name==names[0] else [-v for v in x['a']]
            for j,v in enumerate(vector(own)):
                store(name,r,A0+j,'')
                store(name,r,D0+j,v)
            store(name,r,MNO,'')
            store(name,r,ENT,'')
        for field in (REM,MNO):
            label=value(name,r,k['c0']+field)
            stats=groups[name,field,str(label).casefold()]
            stats[0]+=1
            stats[1]+=isinstance(value(name,r,k['c0']+A0+4),(int,float))
            stats[2]+=sum(x['a'][1:])
    for name,k in info.items():
        if k['h']<=1:continue
        for cell in wb[name][k['h']-1]:
            if cell.data_type!='f':continue
            vals=[value(name,r,cell.column) for r in k['rows']]
            caches[name][cell.coordinate]=round(sum(v for v in vals if isinstance(v,(int,float))),2)
    ws=wb['Reco Summary']
    summary_cache=caches[ws.title]
    start=6
    for field in (REM,MNO):
        r=start
        seen=set()
        while ws.cell(r,1).value!='Total':
            key=str(ws.cell(r,1).value).casefold()
            local_io.require(key not in seen)
            seen.add(key)
            values=list(groups[names[0],field,key])
            for name in names[1:]:
                count,_,amount=groups[name,field,key]
                values.extend([count,amount])
            if field==MNO:values.append(values[2]-sum(values[4::2]))
            for col,v in enumerate(values,2):summary_cache[ws.cell(r,col).coordinate]=round(v,2)
            r+=1
        for cell in ws[r]:
            if cell.data_type=='f':
                summary_cache[cell.coordinate]=round(sum(summary_cache[ws.cell(i,cell.column).coordinate] for i in range(start,r)),2)
        if field==REM:
            for j,name in enumerate(names):
                col=4+2*j
                amount=round(sum(sum(x['a'][1:]) for x in (T if j else B) if x['s']==name),2)
                summary_cache[ws.cell(r+1,col).coordinate]=amount
                local_io.require(abs(summary_cache[ws.cell(r,col).coordinate]-amount)<.01)
                local_io.require(summary_cache[ws.cell(r,2 if j==0 else col-1).coordinate]==len(info[name]['rows']))
        start=r+5
    return caches


def with_results(xml,cache):
    from lxml import etree
    root=etree.fromstring(xml,parser=etree.XMLParser(resolve_entities=False,no_network=True))
    ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    for formula in root.iter(ns+'f'):
        cell=formula.getparent()
        result=cache[cell.get('r')]
        if isinstance(result,str):cell.set('t','str')
        v=cell.find(ns+'v')
        if v is None:v=etree.SubElement(cell,ns+'v')
        v.text=str(result)
    return etree.tostring(root,encoding='UTF-8')


def serialize(wb,caches):
    # openpyxl's normal WorksheetWriter uses a named, disk-backed temporary file.
    from openpyxl.writer.excel import ExcelWriter, WorksheetWriter, SpreadsheetDrawing
    from zipfile import ZipFile, ZIP_DEFLATED
    class MemoryWriter(ExcelWriter):
        def write_worksheet(self, ws):
            ws._drawing = SpreadsheetDrawing()
            writer = WorksheetWriter(ws, out=io.BytesIO())
            writer.write()
            ws._rels = writer._rels
            self._archive.writestr(ws.path[1:], with_results(writer.out.getvalue(),caches[ws.title]))
            self.manifest.append(ws)
    stream = io.BytesIO()
    with ZipFile(stream,'w',ZIP_DEFLATED) as archive:
        MemoryWriter(wb,archive).write_data()
    saved = openpyxl.load_workbook(stream,keep_links=False)
    local_io.require(saved.sheetnames == wb.sheetnames)
    for ws in wb:
        for x in ws._cells.values():
            if x.value is None: continue
            y = saved[ws.title][x.coordinate]
            local_io.require(y.value == x.value and y.data_type == x.data_type)
    values=openpyxl.load_workbook(stream,read_only=True,data_only=True,keep_links=False)
    for ws in values:
        expected=caches[ws.title]
        for row in ws:
            for cell in row:
                pos=getattr(cell,'coordinate',None)
                if pos in expected:
                    want=expected.pop(pos)
                    local_io.require(cell.value==want or (want=='' and cell.value is None))
        local_io.require(not expected)
    values.close()
    return stream


def run(src, out, register, two_b, limit=5, start=None, mapping=None, minor=500, selected_only=False):
    local_io.require(Path(src).suffix.lower()=='.xlsx' and 0 < limit <= minor <= 1e9)
    data = local_io.snapshot(src)
    source = local_io.workbook(data)
    names = [register]+two_b
    local_io.require(two_b and len(set(names))==len(names) and set(names)<=set(source.sheetnames) and (selected_only or len(names)==len(source.sheetnames)))
    # Only visible cell values cross this boundary. Rebuild allowed styles. Strip properties,
    # print settings, names, relationships, comments, drawings or application metadata.
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for sheet in source:
        if sheet.title not in names:continue
        target = wb.create_sheet(sheet.title)
        for k,d in sheet.column_dimensions.items():
            if d.width:target.column_dimensions[k].width=min(120,max(3,d.width))
        for k,d in sheet.row_dimensions.items():
            if d.height:target.row_dimensions[k].height=min(200,max(10,d.height))
        if sheet.freeze_panes:target.freeze_panes=sheet.freeze_panes
        for x in sheet._cells.values():
            if x.value is None: continue
            local_io.require(not str(x.value).lstrip().startswith('='))
            y=target.cell(x.row,x.column,x.value)
            if x.data_type=='s':y.data_type='s'
            if x.number_format in openpyxl.styles.numbers.BUILTIN_FORMATS.values() or re.fullmatch(
                    r'(?i)[#0,.%() /+-]{1,48}|[dmyhsa/: .-]{1,36}',x.number_format):
                if x.number_format not in (';;;',''):y.number_format=x.number_format
            y.font=Font(name='Calibri',size=min(24,max(8,x.font.sz or 11)),bold=x.font.b,italic=x.font.i)
            y.alignment=Alignment(horizontal=x.alignment.horizontal,vertical=x.alignment.vertical,wrap_text=x.alignment.wrap_text)
            if x.fill.patternType=='solid' and x.fill.fgColor.type=='rgb' and x.fill.fgColor.rgb[-6:]!='000000':
                rgb=x.fill.fgColor.rgb[-6:]
                if re.fullmatch('[0-9a-fA-F]{6}',rgb) and min(bytes.fromhex(rgb))>=128:
                    y.fill=PatternFill('solid',fgColor=rgb)
            y.border=copy(x.border)
        for area in sheet.merged_cells.ranges:
            target.merge_cells(str(area))
    wv = wb
    local_io.require(set(start or {})<=set(names) and set(mapping or {})<=set(REG)|set(REG_OPT))
    for colname in [*(start or {}).values(), *(mapping or {}).values()]:
        local_io.require(1 <= CI(colname) <= 256)
    for n in [register] + two_b:
        if n not in wb.sheetnames: raise Stop(f'Sheet not found: {n}. Available: ' + ', '.join(wb.sheetnames))
    if 'reco summary' in {name.casefold() for name in wb.sheetnames}: raise Stop('This file already has a reco. Start from the original workbook.')
    h, col = columns(wv[register], REG, REG_OPT, mapping); B = read(wv[register], wb[register], h, col, False)
    for b in B: b['kind'] = str(b.get('type') or 'ITC').strip()
    tabs = []; T = []
    for n in two_b:
        x, c = columns(wv[n], TWOB, TWOB_OPT); tabs.append((n, x, c)); T += read(wv[n], wb[n], x, c, True)
    local_io.require(B and T)
    if len({t['recipient'] for t in T}) > 1 and ('recipient' not in col or any(not b['recipient'] for b in B if b['kind'] == 'ITC')):
        raise Stop('2B has more than one company GSTIN but the register does not show it on every ITC line. Reconcile one GSTIN at a time.')
    if len({t['recipient'] for t in T}) == 1:
        if len({key(b['state']) for b in B if b.get('state')}) > 1: raise Stop('The register has more than one state but 2B has one company GSTIN. Filter the register to that state first.')
        if any(b['recipient'] and b['recipient'] != T[0]['recipient'] for b in B): raise Stop('The register and 2B are for different company GSTINs.')
    for name,header,columns_ in [(register,h,col)]+tabs:
        local_io.require(all(a.max_row<header for a in wb[name].merged_cells.ranges))
        local_io.require(all(wb[name].cell(x['r'],j).data_type!='e' for x in (B if name==register else T) if x['s']==name for j in columns_.values()))
    local_io.require(max(len(B),len(T))<=local_io.ROWS and len(set(b["kind"] for b in B))<=50)
    from engine import gstin_valid
    local_io.require(all(not b['recipient'] or gstin_valid(b['recipient']) for b in B))
    local_io.require(B and T and all(gstin_valid(x['supplier']) and key(x['inv']) and x['date'] for x in B+T))
    local_io.require(all(gstin_valid(t['recipient']) and not t.get('cess') for t in T))
    local_io.require(all(not re.search(r'[*?~]',b['kind']) for b in B))
    links, un, doubt, split = match(B, T, limit)
    for side in ('B','T'):
        used=[id(x) for link in links for x in link[side]]
        local_io.require(len(set(used))==len(used))
    notes = open_remarks(B, T, links, un, doubt); info = write(wb, (register, h, col), tabs, B, T, links, notes, limit, start or {}, minor)
    for sheet in wb:
        for x in sheet._cells.values():
            if x.data_type=='f': local_io.require(len(x.value)<=8192)
    stream = serialize(wb,calculated(wb,info,B,T,links,limit,minor))
    local_io.publish(out,stream,[(src,local_io.digest(data))])
    return links, notes, out


def main():
    p = local_io.Parser(description=__doc__)
    p.add_argument('--workbook', required=True); p.add_argument('--output', required=True, help='new file; must not exist')
    p.add_argument('--register', default='ITCR', help='ITC register sheet')
    p.add_argument('--two-b', nargs='+', required=True, help='2B sheets, oldest first; the order gives Matched-1, Matched-2 ...')
    p.add_argument('--start', nargs='*', default=[], metavar='SHEET=COLUMN', help='first new column per sheet; default is the next free one')
    p.add_argument('--map', nargs='*', default=[], metavar='FIELD=COLUMN', help='register column when its header is unclear')
    p.add_argument('--limit', type=float, default=5); p.add_argument('--minor', type=float, default=500, help='largest GST difference called Minor Mismatch')
    local_io.limits(p)
    p.add_argument('--selected-only',action='store_true')
    a = p.parse_args(); local_io.configure(a); pair = lambda v: dict(x.rsplit('=', 1) for x in v)
    run(a.workbook, a.output, a.register, a.two_b, a.limit, pair(a.start), pair(a.map), a.minor,a.selected_only)



if __name__ == '__main__':
    try:
        main()
    except Exception:
        sys.exit('Blocked. Check local paths, source sheets, values and limits.')
