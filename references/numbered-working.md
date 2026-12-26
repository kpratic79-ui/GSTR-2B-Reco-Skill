# Numbered working for the monthly helper

Use this layout for monthly exports. Keep inputs read-only. For a combined workbook see [simple layout](simple-workbook-reco.md).

## Presentation

Start with ITC Register and GSTR-2B. Use filterable headers, filtered subtotals above, dark blue original headers, orange opposite amounts and light blue differences. Put the same comparison ID and numeric code on both sides. The default columns are J for Pair ID and Q for Reco Code. Keep a linked lookup of the opposite taxable amount and reported value. Display AA through AO in this order.

- AA to AG contain GSTR-2B Invoice No, GSTR-2B Month, GSTR-2B IGST, GSTR-2B CGST, GSTR-2B SGST, GSTR-2B Cess and GSTR-2B Tax. On the 2B sheet, replace GSTR-2B with ITCR.
- AH to AM contain Taxable Difference, IGST Difference, CGST Difference, SGST Difference, Cess Difference and Tax Difference. Use register minus 2B on both tabs, including signed one-sided amounts. Show no opposite amount for an unpaired row. Leave unknown amounts and dependent differences blank. Keep true zero numeric.
- AN is Difference Reasons. Show only changed fields with short numbers, such as 2 IGST, 3 CGST, 4 SGST. These field numbers are separate from the match method in AO. Leave AN empty when nothing differs. For an exception without a pair, show the precise reason.
- AO is Reco Remarks. Use the leading code, an en dash and a short explanation referencing the opposite side. No generic review requests, candidate lists or next-action instructions in these sheets or the normal chat summary.

Calculate opposite fields, totals, differences, reasons, codes, remarks and summaries with workbook formulas. The matching engine supplies source IDs, supported split allocation, unique pairs, number similarity and exception evidence. Re-run for changed source populations, identities or matching rules. Excel recalculates the comparison for assigned pairs and does not discover new pairs. Sorting a working sheet must retain the correct opposite invoice. Supported rate lines are grouped once per document, with source IDs and a Lines breakdown. Count paired invoices once, never add mirrored differences together. Use GSTIN totals for the full population, including unmatched rows on both sides. Blank inputs suppress affected net differences.

## Stable numbering

1. Invoice number, GSTINs, date and amounts match.
2. Invoice number agrees with a small amount difference within the matching limit. This is Almost matched.
3. Invoice number, recipient, date, type and amounts agree, vendor GSTIN differs. Comparison only.
4. Both GSTINs, date and amounts agree, invoice numbers differ. Retain the alternate link classification internally.
5. Similar invoice numbers and amounts within ±100. Includes punctuation and a single character edit or transposition on normalized numbers of at least five characters. Exact date and amount ties take code 4 first.
6. Both GSTINs agree, invoice numbers and dates differ, amounts within ±100 in the same invoice FY.
7. Both GSTINs and date agree, invoice numbers differ and amounts are within ±100 after the earlier tests.
8. Repeated or competing matches. Do not choose an arbitrary opposite invoice.
9. Invoice details differ, including date, tax-head, amount or unresolved leading-zero and O/0 conflicts. Show the differing fields.
10. Not in 2B on the register, or Not in ITCR on 2B.
11. Specific source exception such as missing IGST, amendment, separate section, history or incomplete counterpart. Name the exception.
12. Booking and 2B months differ for a supported cross-period link. Use only with verified period coverage.

Display codes describe the comparison. Request the audit layout to inspect engine status. Keep the default inclusive INR 5 matching limit. Codes 5 to 7 can display wider differences without expanding automatic acceptance. Require reciprocal uniqueness, same recipient, document type, sign, compatible heads and complete evidence. Compare each amount, total tax and reported value where present. Never use a conflicting primary match, ambiguous records or user-specific one-off decisions to create wider links. A vendor GSTIN difference is never an automatic match. No display code determines claim eligibility.

Use the default command for these working papers. Use --audit-layout only when specifically requested for the old technical output. Test changes with scripts/test_numbered_reco.py and scripts/validate_synthetic.py. Verify the current supplied format separately.
