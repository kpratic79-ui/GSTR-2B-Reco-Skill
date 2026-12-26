# Document evidence across statement months

An earlier version had a gap in alternate matching: the engine validated date and signed amounts, returned `Timing difference`, then discarded that candidate because the alternate graph admitted only `Matched`/`Almost matched`. This incorrectly left some unique documents as only in books/2B. It could also hide a competing candidate and produce misleading uniqueness.

The alternate graph now admits `Timing difference` as documentary evidence, after the same GSTIN, type/sign, date, value/head and tolerance checks. The final status stays `Timing difference`; public `CONFIDENT` remains limited to Matched/Almost matched. This change does not assert current eligibility, earlier non-availment or reclaim entitlement. Never change source posting/2B periods to obtain a match.

Apply both-direction uniqueness across all supplied periods. A same-period candidate competing with a cross-period candidate must remain ambiguous. Respect reserved exact identities and never bypass an exact-key mismatch. Retain differences and original invoice strings on accepted alternate links.

Regression command: `python scripts/test_cross_period.py`. Seven synthetic known-answer cases run in both directions: single and multiple unique late-2B alternatives, tied late alternatives, mixed-month competition, protected primary conflicts, the inclusive INR5 edge and the first paise outside it. Also rerun `scripts/validate_synthetic.py` after matching changes.

When comparing with a client's working paper, distinguish its match labels from independently supported source links. Match reordered 2B rows by complete source identity and signed amount signature, not row position. Keep differences in invoice date, supplier GSTIN, document type, amounts or duplicate consumption in review until evidence resolves them. A reference workbook's claim decision is not evidence available in the original two extracts.
