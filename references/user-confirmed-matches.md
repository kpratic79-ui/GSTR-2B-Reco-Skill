# User-confirmed reference matches

When the user supplies a final working and explicitly says records they marked Matching/Almost Matching are to be treated as matched, accept those exact reviewed rows in the business outcome. Show `Matched (user confirmed)` or `Almost matched (user confirmed)` for machine-review rows they have accepted. Do not continue presenting these as awaiting their matching decision.

Reference labels alone, without this user authorization, are evidence to compare. Bind an authorized decision to the specific supplied file SHA256, sheet/row and source IDs. Never transfer acceptance to another month, similarly numbered invoice or another GSTIN. The metadata helper `scripts/review_decisions.py` applies authorized decisions while preserving every original input, engine status, discrepancy flag and allocation. Run `scripts/test_review_decisions.py` after changes to this behavior.

Keep the user's overall accepted count and the engine exception count separately visible. A user-confirmed match can retain an invoice-date, supplier-GSTIN, tax-head, amount, history or duplicate-allocation flag. Preserve raw differing values and warn on unresolved counterpart identity or reused targets; do not fabricate a unique allocation or erase a residual. Treat the accepted decision as documentary review, not proof of eligibility, prior non-availment, or filing readiness.

For learning, investigate why the engine differed and adopt only reproducible, corroborated patterns that preserve registration identity, signed heads, source allocation and the default inclusive INR5 policy. User acceptance of specific exceptions does not authorize globally ignoring dates, GSTINs, duplicates or amounts for future unattended matching. Keep automatic inference and explicitly authorized review decisions distinguishable.

In comparison reports retain both the original machine assessment and the new overall decision. Update the summary, reconcile accepted and unaccepted populations, reopen the new output and preserve originals. The monthly CLI still emits engine results only; an explicitly approved reference-decision overlay is a separate review step.
