"""Apply explicitly authorized reference decisions as metadata, without reallocating sources."""
from copy import deepcopy
import re
LABELS = {'Matching': 'Matched (user confirmed)', 'Almost Matching': 'Almost matched (user confirmed)'}

def apply_reference_decisions(rows, *, user_confirmed=False):
    if type(user_confirmed) is not bool:
        raise ValueError('Explicit boolean confirmation required')
    out=[]; seen=set()
    for row in rows:
        r=deepcopy(row)
        rid=r.get('row_id')
        if not isinstance(rid,str) or not rid.strip() or rid in seen:
            raise ValueError('Missing or duplicate stable reference row ID')
        seen.add(rid)
        r['accepted_by_user']=False
        r['overall_decision']=r.get('engine_status','Needs review')
        r['decision_basis']='Engine assessment; no explicit user acceptance applied'
        if user_confirmed:
            if r.get('reference_status') not in LABELS:
                raise ValueError('Reference status is not Matching or Almost Matching')
            if not re.fullmatch(r'[0-9a-fA-F]{64}',r.get('reference_sha256','')) or not isinstance(r.get('reference_locator'),str) or not r['reference_locator'].strip():
                raise ValueError('Reference source hash and exact row locator required')
            r['accepted_by_user']=True
            r['overall_decision']=LABELS[r['reference_status']]
            r['decision_basis']='Explicit user acceptance of supplied final working; original engine status, evidence and exceptions retained'
        out.append(r)
    return out
