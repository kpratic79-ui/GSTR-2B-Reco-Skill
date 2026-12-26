"""Private, deterministic factual reconciliation. No tax eligibility decisions."""
from collections import defaultdict, Counter
from datetime import date
from decimal import Decimal, InvalidOperation
import re
import unicodedata

HEADS = ('taxable', 'igst', 'cgst', 'sgst', 'cess')
CONFIDENT = {'Matched', 'Almost matched'}
# Date and signed amounts have passed before _comparison reports a period difference.
DOCUMENT_LINKABLE = CONFIDENT | {'Timing difference'}
ZERO = Decimal('0')
LIMIT = Decimal('5')


def gstin_valid(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]', value):
        return False
    if not 1 <= int(value[:2]) <= 38:
        return False
    alphabet = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    factor, total = 2, 0
    for char in reversed(value[:-1]):
        n = alphabet.index(char) * factor
        total += n // 36 + n % 36
        factor = 3 - factor
    return alphabet[(36 - total % 36) % 36] == value[-1]


def normalize_invoice(value):
    # Punctuation only. Never remove leading zeros or replace O with 0.
    return re.sub(r'[^A-Z0-9]', '', value.upper())


def issue(row):
    for name in ('recipient', 'supplier'):
        if not gstin_valid(row.get(name)):
            return 'Needs review', 'E_GSTIN: missing, invalid format/checksum or state in ' + name
    if row.get('doc_type') not in ('INVOICE', 'CREDIT_NOTE', 'DEBIT_NOTE'):
        return 'Needs review', 'E_TYPE: unsupported/missing document type'
    if not isinstance(row.get('invoice'), str) or not row['invoice'].strip():
        return 'Needs review', 'E_IDENTIFIER: invoice must be nonblank text'
    try:
        if date.fromisoformat(row['date']).isoformat() != row['date']:
            raise ValueError()
        if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', row['period']):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        return 'Needs review', 'E_DATE_PERIOD: missing or invalid ISO invoice date/period'
    for h in HEADS:
        if row.get(h) is None:
            return 'Needs review', 'E_BLANK_AMOUNT: ' + h + ' is unknown, not zero'
        if not isinstance(row[h], Decimal) or not row[h].is_finite():
            return 'Needs review', 'E_AMOUNT: amounts must be finite Decimals: ' + h
    values = [row[h] for h in HEADS]
    if row['doc_type'] == 'CREDIT_NOTE' and any(v > 0 for v in values):
        return 'Needs review', 'E_SIGN: credit note requires signed negative/zero amounts'
    if row['doc_type'] != 'CREDIT_NOTE' and any(v < 0 for v in values):
        return 'Needs review', 'E_SIGN: negative invoice/debit note requires source review'
    if row.get('amendment'):
        return 'Amendment review', 'E_AMENDMENT: establish original/revised/delta chain before matching'
    section = str(row.get('section', 'normal')).upper()
    if section in ('RCM', 'IMPORT', 'ISD'):
        return section + ' review', 'E_SECTION: separate evidence-dependent ' + section + ' schedule'
    if section not in ('NORMAL', 'B2B', 'CDNR'):
        return 'Needs review', 'E_SECTION_UNSUPPORTED: ' + section
    if str(row.get('eligibility', '')).lower() in ('no', 'ineligible', 'blocked'):
        return 'Eligibility review', 'E_ELIGIBILITY: source eligibility exception; not decided by matching'
    if row.get('history') in ('unverified_prior', 'unlinked_reversal', 'unlinked_reclaim', 'already_claimed'):
        return 'History review', 'E_HISTORY: prior availment/reversal evidence required'
    invoice_day = date.fromisoformat(row['date'])
    return_day = date.fromisoformat(row['period'] + '-01')
    if row['date'][:7] > row['period']:
        return 'Needs review', 'E_FUTURE_DATE: invoice month follows supplied reporting period; verify date/period'
    invoice_fy = invoice_day.year - (invoice_day.month < 4)
    return_fy = return_day.year - (return_day.month < 4)
    if invoice_fy < return_fy and row.get('history') not in ('verified_unclaimed', 'verified_reversal'):
        return 'History review', 'E_PRIOR_FY: earlier financial-year invoice; prior claim/reversal evidence not supplied'
    if row.get('pos') not in (None, ''):
        pos = str(row['pos'])
        if not re.fullmatch(r'\d{2}', pos):
            return 'Needs review', 'E_POS: place-of-supply code needs mapping/source verification'
        if (row['supplier'][:2] == pos and row['igst'] != 0) or (row['supplier'][:2] != pos and (row['cgst'] != 0 or row['sgst'] != 0)):
            return 'Needs review', 'E_POS_HEAD: suspected supply/head inconsistency; verify invoice, POS and exceptions'
    if row.get('gross') is not None:
        if not isinstance(row['gross'], Decimal) or not row['gross'].is_finite():
            return 'Needs review', 'E_AMOUNT: gross must be finite Decimal'
    return None


def _group(rows):
    """Aggregate only explicitly evidenced split groups with identical identity."""
    groups = defaultdict(list)
    for row in rows:
        groups[row.get('split_group') or ('single', row['id'])].append(row)
    result = []
    identity = ('recipient', 'supplier', 'doc_type', 'invoice', 'date', 'period', 'section', 'amendment', 'history', 'eligibility')
    for group in groups.values():
        if len(group) > 1:
            consistent = len({tuple(r.get(k) for k in identity) for r in group}) == 1
            if not consistent or not all(r.get('split_evidence') for r in group) or any(issue(r) for r in group):
                for r in group:
                    result.append(dict(r, _ids=[r['id']], _group_issue=True))
                continue
        r = dict(group[0], _ids=[r['id'] for r in group])
        if len(group) > 1:
            for h in HEADS:
                r[h] = sum((v[h] for v in group), ZERO)
            if all(v.get('gross') is not None for v in group):
                r['gross'] = sum((v['gross'] for v in group), ZERO)
            else:
                r.pop('gross', None)
        result.append(r)
    return result


def _key(r):
    return r['recipient'], r['supplier'], r['doc_type'], r['invoice']


def _comparison(b, t, limit=LIMIT):
    if b['invoice'] != t['invoice']:
        if not any(b[h] for h in HEADS) or not any(t[h] for h in HEADS):
            return 'Needs review', 'E_ZERO_ALTERNATE: all-zero values do not corroborate differing invoice identities'
        bn, tn = normalize_invoice(b['invoice']), normalize_invoice(t['invoice'])
        digits = lambda s: re.sub(r'\d+', lambda m: str(int(m[0])), s)
        if bn != tn and (bn.replace('O', '0') == tn.replace('O', '0') or digits(bn) == digits(tn)):
            return 'Needs review', 'E_LOOKALIKE: O/0 or leading-zero identity cannot be assumed'
    if b['date'] != t['date']:
        return 'Date mismatch', 'E_DATE: exact document identity but invoice dates differ'
    delta = {h: b[h] - t[h] for h in HEADS}
    for h in HEADS[1:]:
        if (b[h] == 0) != (t[h] == 0) or b[h] * t[h] < 0:
            return 'Mismatch', 'E_TAX_HEAD: zero/nonzero or sign conflict in ' + h
    total = sum((delta[h] for h in HEADS[1:]), ZERO)
    if any(abs(v) > limit for v in delta.values()) or abs(total) > limit:
        return 'Mismatch', f'E_TOLERANCE: exceeds INR {limit} by head, taxable value or total tax'
    if b.get('gross') is not None and t.get('gross') is not None:
        if abs(b['gross'] - t['gross']) > limit:
            return 'Mismatch', f'E_GROSS: gross difference exceeds INR {limit}'
    if b['period'] != t['period']:
        return 'Timing difference', 'E_TIMING: book/2B periods differ; prior/subsequent period evidence needed'
    different = any(delta.values()) or (b.get('gross') is not None and t.get('gross') is not None and b['gross'] != t['gross'])
    if b['invoice'] != t['invoice'] or different:
        return 'Almost matched', 'E_ALMOST: safe documentary link; preserve every original identifier and signed difference'
    return 'Matched', 'Exact identity, invoice date and signed amounts'


def _name_key(name):
    if not isinstance(name, str):return ''
    return ''.join(c for c in unicodedata.normalize('NFKC', name).casefold() if c.isalnum())

def _candidate_review(books, two_b, records, limit):
    # Never edits document allocation or upgrades a review to a confirmed match.
    # Index both sides, then visit per-anchor shortlists. Never consume a source row.
    sides=(('books','2B',books),('two_b','Books',two_b))
    linked=[{},{}]
    for rec in records:
        if rec['status'] in CONFIDENT:
            continue
        for j,(side,_,_) in enumerate(sides):
            for i in rec[side]:linked[j][i]=rec
    choices=defaultdict(list); counts=Counter(); truncated=Counter()
    def vals(r):
        head=tuple(r.get(h) for h in HEADS)
        if all(isinstance(x,Decimal) and x.is_finite() for x in head):
            return head
    def candidates_key(r,x):
        g,s,k=r['recipient'],r['supplier'],r['doc_type']
        raw=normalize_invoice(r['invoice'])
        day=r['date']; sgn=-1 if any(v<0 for v in x) else 1
        value_bin=int(x[0]//limit)
        tax_bin=int(sum(x[1:],ZERO)//limit)
        yield (0,g,s,k,day,sgn,value_bin)
        if raw:
            yield (1,g,s,k,raw,sgn,value_bin)
            yield (2,g,k,raw,day,sgn,value_bin)
            yield (3,s,k,raw,day,sgn,value_bin)
        yield (4,g,s,k,day,sgn,tax_bin)
    def eligible(j, rows):
        for r in rows:
            if r['id'] not in linked[j]:
                continue
            if not all(isinstance(r.get(k),str) and r[k] for k in ('id','recipient','supplier','invoice','date','doc_type')):
                continue
            x=vals(r)
            if x is None or not any(x):
                continue
            if not gstin_valid(r['recipient']) or r['doc_type'] not in ('INVOICE','DEBIT_NOTE','CREDIT_NOTE'):
                continue
            if r.get('amendment') or str(r.get('section','normal')).upper() not in ('NORMAL','B2B','CDNR'):
                continue
            if any(v<0 for v in x) and any(v>0 for v in x):
                continue
            yield r,x
    dest=defaultdict(list)
    for t,y in eligible(1,two_b):
        for key in candidates_key(t,y):
            dest[key].append((t,y))
    def add(j,r,o,label,delta):
        k=(j,r['id'])
        counts[k]+=1
        loc=o.get('locator') or o['id']
        e={'method':label,'counterpart_id':o['id'],'counterpart_locator':loc,
           'counterpart_invoice':o['invoice'],'counterpart_date':o['date'],'counterpart_supplier':o['supplier'],
           'counterpart_recipient':o['recipient'],'delta_amounts':{h:str(v) for h,v in zip(HEADS,delta)}}
        old=choices[k]
        if len(old)<4:
            old.append(e)
            return
        rank={'same GSTINs, date and amounts':0,'normalized invoice and amounts; check date':1,
              'supplier GSTIN differs; verify':2,'recipient GSTIN differs; never matched':3,
              'tax heads agree; taxable value differs':4}
        ek=lambda q:(rank[q['method']],sum(abs(Decimal(v)) for v in q['delta_amounts'].values()),q['counterpart_id'])
        i=max(range(len(old)),key=lambda j0:ek(old[j0]))
        if ek(e)<ek(old[i]):old[i]=e
    # Identical shortlists are capped. A capped bucket advertises incomplete search, not a match.
    flagged_buckets=set()
    for b,x in eligible(0,books):
        shortlist={}
        bkey=(0,b['id'])
        for key in candidates_key(b,x):
            for d in (-2,-1,0,1,2):
                nkey=(*key[:-1],key[-1]+d)
                peak=dest.get(nkey,())
                if len(peak)>100:
                    truncated[bkey]=1
                    flagged_buckets.add(nkey)
                    continue
                for t,y in peak:
                    shortlist[t['id']]=(t,y)
        for t,y in shortlist.values():
            delta=tuple(u-v for u,v in zip(x,y))
            if any(u*v<0 for u,v in zip(x,y)):continue
            same_tax=all(abs(v)<=limit for v in delta[1:]) and abs(sum(delta[1:],ZERO))<=limit
            if not same_tax:continue
            same_amt=abs(delta[0])<=limit
            same_rec=b['recipient']==t['recipient']
            same_sup=b['supplier']==t['supplier']
            same_day=b['date']==t['date']
            a,c=normalize_invoice(b['invoice']),normalize_invoice(t['invoice'])
            same_doc=bool(a and a==c)
            if same_rec and same_sup and same_day and same_amt:label='same GSTINs, date and amounts'
            elif same_rec and same_sup and same_doc and same_amt:label='normalized invoice and amounts; check date'
            elif same_rec and not same_sup and same_doc and same_day and same_amt:label='supplier GSTIN differs; verify'
            elif not same_rec and same_sup and same_doc and same_day and same_amt:label='recipient GSTIN differs; never matched'
            elif same_rec and same_sup and same_day and not same_amt and sum(x[1:],ZERO) and sum(y[1:],ZERO):
                label='tax heads agree; taxable value differs'
            else:continue
            bb,tt=linked[0][b['id']],linked[1][t['id']]
            # The existing paired row is already identified; add only a competing clue.
            if bb is tt and bb['books'] and bb['two_b']:continue
            add(0,b,t,label,delta);add(1,t,b,label,tuple(-x for x in delta))
    for key in flagged_buckets:
        for t,y in dest[key]:truncated[(1,t['id'])]=1
    for k in counts.keys()|truncated.keys():
        j,i=k
        r=linked[j][i]
        bucket=r.setdefault('candidate_evidence',[])
        for e in choices[k]:bucket.append({'source_id':i,'source_side':sides[j][0],**e})
        r['candidate_count']=r.get('candidate_count',0)+counts[k]
        if truncated[k]:r['candidate_bucket_limited']=True
    for rec in records:
        hints=rec.get('candidate_evidence',[])
        if hints:
            rec['reason']+=' | Review candidate: '+ '; '.join(h['method']+' ('+h['counterpart_locator']+')' for h in hints[:2])
        if rec.get('candidate_bucket_limited'):
            rec['reason']+=' | Dense candidate group: use source evidence; no alternate forced'
    return {'records_with_candidate_evidence':sum(bool(r.get('candidate_evidence')) for r in records),
            'records_with_capped_buckets':sum(bool(r.get('candidate_bucket_limited')) for r in records)}

def reconcile(books, two_b, *, tolerance=LIMIT):
    limit = tolerance
    if not isinstance(limit, Decimal) or not limit.is_finite() or limit <= 0:
        raise ValueError('Tolerance must be a positive finite Decimal')
    for side in (books, two_b):
        ids = [r.get('id') for r in side]
        if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
            raise ValueError('E_ROW_ID: blank/duplicate source row IDs; cannot account for population')
    records, done = [], [set(), set()]
    grouped = [_group(books), _group(two_b)]

    def emit(b, t, status, method, reason):
        record = {'books': [] if b is None else b['_ids'], 'two_b': [] if t is None else t['_ids'],
                  'status': status, 'method': method, 'reason': reason}
        for side, name in enumerate(('books', 'two_b')):
            if done[side].intersection(record[name]):
                raise ValueError('E_REUSE: duplicate source assignment')
            done[side].update(record[name])
        warnings = []
        for side, r in (('Books', b), ('2B', t)):
            if r is None:
                continue
            vs = [r.get(h) for h in HEADS]
            signed = all(isinstance(v, Decimal) and v.is_finite() for v in vs)
            if not signed:
                continue
            if isinstance(r.get('gross'), Decimal) and r['gross'].is_finite():
                if abs(r['gross'] - sum(vs, ZERO)) > Decimal('0.01'):
                    warnings.append(side + ': reported gross differs from taxable plus listed taxes; verify other charges/components')
            if r.get('pos') not in (None, '') and vs[2] != vs[3] and abs(vs[2] - vs[3]) > Decimal('0.01'):
                warnings.append(side + ': unequal CGST and SGST/UTGST; verify source tax heads and context')
        if b and t and b['supplier']==t['supplier'] and b['recipient']==t['recipient']:
            names=[_name_key(r.get('vendor_name')) for r in (b,t)]
            if names[0] and names[1] and names[0]!=names[1]:
                warnings.append('Vendor names differ; GSTIN identity retained. Check vendor master spelling or trade name.')
        if warnings:
            record['source_warnings'] = warnings
            record['reason'] += ' | ' + ' | '.join(warnings)
        records.append(record)

    good = [[], []]
    invalid_keys = [set(), set()]
    for side in range(2):
        for r in grouped[side]:
            problem = ('Needs review', 'E_SPLIT: inconsistent/unsupported split group') if r.get('_group_issue') else issue(r)
            if problem:
                if all(isinstance(r.get(k), str) for k in ('recipient', 'supplier', 'doc_type', 'invoice')):
                    invalid_keys[side].add(_key(r))
                emit(r if side == 0 else None, r if side == 1 else None, *problem[:1], 'validation', problem[1])
            else:
                good[side].append(r)
    # Reserve all primary identity conflicts first, including duplicates.
    indexes = [defaultdict(list), defaultdict(list)]
    for side in range(2):
        for r in good[side]:
            if _key(r) in invalid_keys[1-side]:
                emit(r if side == 0 else None, r if side == 1 else None, 'Needs review', 'primary', 'E_PRIMARY_INVALID: counterpart has invalid/incomplete evidence; weaker matching blocked')
            else:
                indexes[side][_key(r)].append(r)
    for key in sorted(indexes[0].keys() | indexes[1].keys()):
        bs, ts = indexes[0].get(key, []), indexes[1].get(key, [])
        # Repeated numbers across invoice years/date can be resolved only by exact date.
        dates = {r['date'] for r in bs + ts}
        if len(dates) > 1 and len(bs) > 1 and len(ts) > 1:
            for day in sorted(dates):
                bd, td = [r for r in bs if r['date'] == day], [r for r in ts if r['date'] == day]
                if len(bd) == len(td) == 1:
                    s, why = _comparison(bd[0], td[0], limit); emit(bd[0], td[0], s, 'primary-date', why)
            bs = [r for r in bs if not done[0].intersection(r['_ids'])]
            ts = [r for r in ts if not done[1].intersection(r['_ids'])]
        if not bs and not ts:
            continue
        if len(bs) == len(ts) == 1:
            s, why = _comparison(bs[0], ts[0], limit); emit(bs[0], ts[0], s, 'primary', why)
        elif len(bs) > 1 or len(ts) > 1:
            for r in bs: emit(r, None, 'Duplicate / ambiguous', 'primary', 'E_DUPLICATE: repeated identity; no unique counterpart')
            for r in ts: emit(None, r, 'Duplicate / ambiguous', 'primary', 'E_DUPLICATE: repeated identity; no unique counterpart')
    # Unmatched primary keys only. Index by both GSTINs/type/date: bounded linear buckets.
    buckets = [defaultdict(list), defaultdict(list)]
    for side in range(2):
        for r in good[side]:
            if not done[side].intersection(r['_ids']):
                buckets[side][(r['recipient'], r['supplier'], r['doc_type'], r['date'])].append(r)
    for key in sorted(buckets[0].keys() | buckets[1].keys()):
        bs, ts = buckets[0].get(key, []), buckets[1].get(key, [])
        # An unresolved many-to-many date bucket is deliberately not greedily assigned.
        if len(bs) == len(ts) == 1:
            b, t = bs[0], ts[0]
            bn, tn = normalize_invoice(b['invoice']), normalize_invoice(t['invoice'])
            if bn != tn and (bn.replace('O', '0') == tn.replace('O', '0') or bn.lstrip('0') == tn.lstrip('0')):
                emit(b, t, 'Needs review', 'alternate', 'E_LOOKALIKE: O/0 or leading-zero identity cannot be assumed')
            else:
                s, why = _comparison(b, t, limit)
                equal = all(b[h] == t[h] for h in HEADS)
                # Same date with a different ID and unsupported values is not a pair.
                if s in DOCUMENT_LINKABLE or why.startswith('E_LOOKALIKE') or (bn and bn==tn):
                    emit(b, t, s, 'alternate-amount' if equal else 'alternate-date', why)
        elif bs and ts:
            # Amount pass permitted only when mutual uniqueness among all date candidates.
            profiles = [defaultdict(list), defaultdict(list)]
            bins = defaultdict(list)
            for r in ts:
                bins[int(r['taxable'] // limit)].append(r)
            plausible_b, plausible_t = set(), set()
            edges_b, edges_t = defaultdict(set), defaultdict(set)
            crowded_bins=set()
            for b in bs:
                ns=tuple(n for n in range(int(b['taxable'] // limit)-2, int(b['taxable'] // limit)+3) if n in bins)
                if sum(len(bins[n]) for n in ns) > 1000:
                    plausible_b.add(b['id']); crowded_bins.update(ns)
                    continue
                for t in (r for n in ns for r in bins[n]):
                    s, why = _comparison(b, t, limit)
                    if s in DOCUMENT_LINKABLE or why.startswith('E_LOOKALIKE'):
                        plausible_b.add(b['id']); plausible_t.add(t['id'])
                    if s in DOCUMENT_LINKABLE:
                        edges_b[b['id']].add(t['id']); edges_t[t['id']].add(b['id'])
            blocked_targets={r['id'] for n in crowded_bins for r in bins[n]}
            plausible_t.update(blocked_targets)
            for side, rows in enumerate((bs, ts)):
                for r in rows:
                    profiles[side][tuple(r[h] for h in HEADS)].append(r)
            for profile in sorted(profiles[0].keys() & profiles[1].keys()):
                bp, tp = profiles[0][profile], profiles[1][profile]
                if len(bp) == len(tp) == 1:
                    b, t = bp[0], tp[0]
                    # Also reject near competing candidates; exact amounts do not prove identity in a crowded bucket.
                    if t['id'] not in blocked_targets and edges_b[b['id']] == {t['id']} and edges_t[t['id']] == {b['id']}:
                        s, why = _comparison(b, t, limit); emit(b, t, s, 'alternate-amount', why)
            t_by_id = {r['id']: r for r in ts}
            for b in bs:
                candidates = edges_b[b['id']]
                if len(candidates) == 1 and not done[0].intersection(b['_ids']):
                    t = t_by_id[next(iter(candidates))]
                    if t['id'] not in blocked_targets and edges_t[t['id']] == {b['id']} and not done[1].intersection(t['_ids']):
                        s, why = _comparison(b, t, limit); emit(b, t, s, 'alternate-date', why)
            for r in bs:
                if not done[0].intersection(r['_ids']) and r['id'] in plausible_b: emit(r, None, 'Duplicate / ambiguous', 'alternate', 'E_MULTI_MATCH: competing/unsafe date/amount candidates; source invoices needed')
            for r in ts:
                if not done[1].intersection(r['_ids']) and r['id'] in plausible_t: emit(None, r, 'Duplicate / ambiguous', 'alternate', 'E_MULTI_MATCH: competing/unsafe date/amount candidates; source invoices needed')
    for side in range(2):
        for r in good[side]:
            if not done[side].intersection(r['_ids']):
                emit(r if side == 0 else None, r if side == 1 else None, 'Only in ITCR' if side == 0 else 'Only in 2B', 'unmatched', 'E_ONLY_SIDE: no exact GSTIN/type/invoice identity or unique corroborated date/amount counterpart; obtain source invoice/other-period evidence')
    totals = []
    for rows in (books, two_b):
        totals.append({h: str(sum((r[h] for r in rows if isinstance(r.get(h), Decimal) and r[h].is_finite()), ZERO)) for h in HEADS})
    controls = {'books': {'count': len(books), 'totals': totals[0]}, 'two_b': {'count': len(two_b), 'totals': totals[1]},
                'unaccounted_rows': sum(len(rows) - len(seen) for rows, seen in zip((books, two_b), done)), 'reused_rows': 0,
                'residual': {h: str(Decimal(totals[0][h]) - Decimal(totals[1][h])) for h in HEADS}}
    controls['unknown_amount_fields'] = sum(not isinstance(r.get(h), Decimal) or not r[h].is_finite() for rows in (books, two_b) for r in rows for h in HEADS)
    controls['amount_controls_complete'] = controls['unknown_amount_fields'] == 0
    # Independently reconstruct assigned populations, not just a shared overall sum.
    for side, name in enumerate(('books', 'two_b')):
        counts = Counter(i for rec in records for i in rec[name])
        if counts != Counter(r['id'] for r in (books, two_b)[side]):
            raise ValueError('E_BALANCE: omitted or reused source rows')
    candidate_metrics=_candidate_review(books,two_b,records,limit)
    return {'records': records, 'controls': controls, 'candidate_metrics':candidate_metrics}
