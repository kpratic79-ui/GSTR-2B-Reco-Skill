# Matching, monthly treatment and verification

## Identity and source population

Keep recipient GSTIN, supplier GSTIN, original document number, document type, date/FY, book period, 2B period, ERP voucher, source locator and tax heads. A financial-year tab is not an invoice-date filter: prior-year invoices may be booked later. A cumulative 2B sheet is not all current-month availability.

Preserve the read-only original. Do not duplicate raw data outside the requested output. Normalize GSTIN case/outer whitespace, dates and invoice formatting in separate helper fields. Retain leading zeros and original identifiers. Any punctuation-stripped or shortened invoice key can collide. Distinguish blank identifiers from zero and text invoice numbers from amounts.

Document type matters: invoice, credit note and debit note with the same number must not collapse. Repeated register rows may be split ledger postings, reversals/rebookings or duplicates; investigate voucher/date/sign before aggregating or excluding. Keep every row in the population accounting.

## Matching order and allocation

My GSTIN means recipient/company GSTIN; Vendor GSTIN means supplier GSTIN. Both must agree in every accepted automated match. Document type/sign and invoice date/FY are validation fields throughout, even when they are not part of a lookup key. Use the same ordered passes in the reverse direction for 2B-only items, including the prior-FY register where available.

| Pass | Candidate key | Conditions for accepting the link |
|---|---|---|
| 1. Primary | My GSTIN + Vendor GSTIN + original invoice number | Verify document type, date/FY, amounts and uniqueness. Reused numbers require date/FY disambiguation. An amount difference above tolerance is an identified document mismatch, not a matched amount. |
| 2. Alternate amounts | My GSTIN + Vendor GSTIN + exact signed amount profile, even if invoice numbers differ | Compare individual tax heads and available comparable taxable/document values, not just total tax. Require a unique candidate on both sides and the same invoice date or independent evidence identifying the same document, such as a shared IRN or verified source invoice. Record both invoice numbers. |
| 3. Alternate date | My GSTIN + Vendor GSTIN + invoice date | Require the same document type, a unique counterpart on both sides and corroborating signed amounts within INR 5. A date-only coincidence is insufficient. Keep differing invoice numbers visible. |
| 4. Other supported combinations | Both GSTINs + normalized invoice number/date/amounts, or both GSTINs + independently verified document reference + amounts | Accept only if the combination establishes the same document without conflicting evidence. Do not add weaker keys merely to increase the match count. |

Use these passes in order across the population, reserving established primary links before weaker passes. Do not accept the first lookup hit, choose a nearest amount among competing invoices, or resolve ties by row order. An exact-key conflict, duplicate or above-tolerance mismatch must not be bypassed by linking that row to a different invoice through a weaker pass. If evidence contradicts the primary identifier, retain the issue for review until the identity is resolved. Consider all plausible competing records within the supplied current/prior-period coverage; do not manufacture uniqueness by ignoring a conflicting historical row or an exact identifier on another record.

Normalized numbers help discover punctuation/spacing variants but do not erase an invoice-number discrepancy. If an amount-based candidate has a different/missing invoice date, obtain independent document evidence before accepting it. Invoice date is distinct from posting date, 2B period and supplier filing period; do not substitute one for another.

Never accept a combination that drops either GSTIN, uses supplier name/PAN alone, uses total tax alone, ignores document type/sign, or relies solely on fuzzy invoice similarity. Differing GSTINs remain a separate identity exception requiring source verification; a matching name/PAN does not prove that either GSTIN is correct.

Aggregate documented split postings or split 2B rate lines where necessary, with a group ID, each constituent source row, allocated amounts and the unallocated balance. Do not perform arbitrary subset-sum searches to force a match. Apply the tolerance once to the complete invoice/group, not repeatedly to each ledger line. Do not duplicate the complete 2B amount onto each book row.

Each accepted allocation must stay within its documented source balance by IGST/CGST/SGST/cess, respecting signed debit/credit-note logic. A source may link to multiple rows only through an explicit allocation that conserves its amount. For example, book split lines of IGST 52.50 each can be almost matched to one 2B invoice of IGST 100; a documented 50/50 allocation consumes only 100 and retains book differences of 2.50 each. The tolerated difference must not create another 5 of 2B availability. Separate confirmed duplicate source imports from genuine repeated/amended documents; preserve the evidence for any exclusion.

For amendments, identify the original, revised and any reversal/delta rows. Determine whether net fields already represent the adjustment before combining them; do not add raw original plus revised plus net a second time. Revision-link keys assist discovery but do not establish the accounting treatment on their own.

## INR 5 tolerance and match status

The user authorizes a reconciliation difference of **-INR 5 through +INR 5 inclusive**. This replaces inferred tolerances from example worksheets. Calculate signed differences as books minus 2B using decimal/source precision, before presentation rounding. At the complete invoice/group level require:

- `abs(difference) <= 5` for **each** IGST, CGST, SGST and cess head, and independently for **total tax including cess**. CGST +4 and SGST +4 fail because total tax differs by 8. IGST +20 and CGST -20 fail even though net tax agrees.
- Comparable taxable value and gross document value, when available on both sides on the same basis, must each also differ by no more than INR 5. If the bases differ, document and establish comparability before an alternate match. Missing required amounts are incomplete evidence, not zeros.
- The same tax-head structure, document type and sign must hold. For automatic acceptance, each head must be zero on both sides or nonzero with the same sign on both sides. A zero-versus-nonzero head stays a tax-head review exception even within INR 5. Do not treat IGST versus CGST/SGST, or an invoice versus a credit note, as acceptable rounding even if small. Report any head differences individually.

Classify linked records explicitly:

- **Matched:** the primary original-invoice identity is established, the compared amounts agree exactly, and date/type/identity evidence does not conflict.
- **Almost matched:** identity is safely established and at least one compared amount has a nonzero difference within tolerance, or an accepted alternate method links differing original invoice numbers even with zero amount difference. State the pass, both original numbers, date evidence and each signed difference. Where an existing format uses `Almost Matching`, document its mapping to this status rather than breaking existing formulas.
- **Mismatch / Review:** any required comparison exceeds INR 5, evidence conflicts, identity/amount information is insufficient, or multiple plausible counterparts remain. Do not classify an ambiguous candidate as almost matched merely because amounts are close. An established exact document with a large difference may remain linked for investigation, without being counted as reconciled.

For example, same verified document and IGST 105 versus 100 is Almost matched (+5); 95 versus 100 is Almost matched (-5); 105.01 versus 100 is Mismatch. Same GSTIN pair, same invoice date and identical values but different invoice numbers can be Almost matched through an alternate pass only when unique and uncontradicted. Two plausible invoices for that combination remain Review.

Keep every tolerated difference in the audit trail and summary; do not overwrite original amounts, zero out residuals, multiply the allowance over split lines, or increase a claim above supported balances. A matching tolerance is not a legal entitlement or permission to claim the difference. Continue the separate eligibility and prior-availment checks.

## Three separate classifications

For each invoice/group record:

- **Match outcome:** Matched / Almost matched with the pass and reason; documented split; value or tax-head mismatch; only in books; only in 2B; ambiguous/duplicate; amendment unresolved. Keep the match status distinct from the allocation method.
- **Timing and history:** book month; invoice FY; 2B month; previous claim amount/month and evidence; reversal amount/month/reason and remaining balance; proposed current claim amount.
- **Treatment:** proposed current claim, earlier-period first claim, substantiated reclaim, hold/pending evidence, already claimed, permanent/temporary reversal candidate, credit-note adjustment, or separate RCM/import/ISD schedule. Tie each to its reason and source.

These are conceptual fields; preserve an existing workbook's labels and formula dependencies in an authorized edit. Map them explicitly rather than replacing local strings casually.

2B visibility alone does not establish eligibility, receipt, invoice validity or non-duplication of a prior claim. A blank historical field is unknown. Check available earlier workings/invoice-level claim records; filed return totals can corroborate an aggregate but cannot allocate a claim to an invoice without more evidence. Record whether evidence is a source document, a client statement, an existing annotation or a derived inference.

For credit notes, preserve source sign and distinguish supplier GST notes from internal book reversals. Link the original invoice, check earlier credit actually availed/reversed and document the proposed adjustment. “Not in books” alone neither proves a reduction nor permits ignoring the note. Do not blanket-net unrelated supplier balances or offset a credit note with an unverified invoice to achieve zero.

Keep first claims of older 2B separate from actual reclaims after a substantiated temporary reversal. Do not infer the latter merely from `2B month < return month`. Do not create a reclaim for permanently reversed credit based only on a template label. Verify period-applicable official guidance before assigning return tables.

## Bridges and control equations

Calculate each tax head independently using source precision and the user's INR 5 rule above. Do not adopt +/-20 or +/-100 from an example workbook. Keep presentation rounding, candidate discovery, accepted almost matches and legally supportable claim amounts distinct; accepted rounding differences must still explain the remaining bridge residual.

For comparable populations:

`Full ITCR + signed, evidenced ITCR adjustments = comparable ITCR`

`Full current 2B + signed, evidenced 2B adjustments = comparable 2B`

`Residual = comparable ITCR - comparable 2B`

Every adjustment needs a category, detailed constituent rows and amount. Categories must not overlap within a bridge. A negative credit-note amount deducted from a full population adds it back; preserve that sign instead of following the word “Less” mechanically. If both sides remove mismatches, remove the respective full book and 2B amounts and retain the actual mismatch in a separate issue listing.

For monthly treatment, distinguish current-period 2B available, proposed claims supported by books, unclaimed/held items, prior-period claims and reclaims. Explain the gross-to-net calculation and avoid adding a reclaim disclosure to net credit a second time. Route separate tax types through their own schedules; do not infer zero because the reference formula hard-codes zero.

For each original invoice and tax head, maintain a balance history that accounts for evidenced claims, reversals, reclaims and credit-note/amendment adjustments. Unknown history prevents a definitive available-balance conclusion. Report amounts held by limits separately from rounding and tax-head mismatches.

The comparison of a 2B appearance month with a return claim month is a timing diagnostic. Explain documented timing movements before concluding that a return or invoice is wrong. Preserve unresolved differences as unresolved with source amounts and required evidence.

## Meaningful verification

- All valid source rows accounted for once: accepted allocation, unmatched, review or evidenced exclusion. Counts and sums must conserve each source population.
- No recipient-GSTIN leakage; invalid/missing GSTINs are exceptions. Do not match across recipients to clear a supplier balance.
- Invoice/credit-note signs, tax-head arithmetic, taxable and document-value differences independently verified. Equal total tax does not clear a head mismatch.
- Duplicate key collisions and many-to-many links surfaced. Prior claim evidence checked before recommending a further claim.
- Primary matches reserved before alternate passes; every accepted alternate is unique in both directions and records its corroboration. Verify zero, +5, -5 and just-outside-5 boundaries, combined-head differences, offsetting head differences and duplicate/date collisions when implementing a matcher. Missing values or weak identity cannot pass by tolerance alone.
- Current-month markers agree with periods. Boundary rows, formula overrides, missing/text dates and appended rows checked. Whole-column sums must not double count a numeric subtotal row.
- Category sums reproduce each comparable-base bridge. Proposed return amounts trace to allocated detail, with unsupported items excluded from confirmed claims and quantified separately.
- Preserve any unfloored negative result and its explanation; a `MAX(0,...)` result or a healthy status message must not conceal it.
- Verify the new local output without launching an office application. State when formulas have not been recalculated.

## Output fields and completion

Use the requested format; do not create an additional report merely to satisfy a fixed template. A full reconciliation ordinarily needs a summary and detail that can answer:

- Which recipient GSTIN and return month? What book/2B periods and source versions were covered?
- Which exact book and 2B rows match, how were they allocated, and what differs by tax head?
- Was credit claimed/reversed earlier, with what evidence and remaining balance?
- What is proposed this month, what is held and why, and what action/evidence is needed?
- How do those rows explain the comparable-base difference and proposed gross/reversal/reclaim/net amounts?

If the user only requests an explanation, answer the supported reason with exact source references instead of doing unrelated remediation. If sources are incomplete, complete the independent factual work and clearly identify the dependent decisions that remain pending. Do not describe aggregate agreement, a small net residual or locally passing calculations as an authenticated filing verification.
