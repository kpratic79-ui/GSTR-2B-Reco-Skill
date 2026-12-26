# Advanced 2B matching QA matrix

| Evidence pattern | Accepted action | Expected review outcome |
|---|---|---|
| Both GSTINs, date, identifiers and signed fields agree; spelling or trade name differs | Match using GSTIN and document evidence | Vendor-name difference retained |
| Formatting or a migrated number differs; GSTINs, date, signed values agree; no competing candidates | Separate Almost matched relationship | Original IDs and reason retained |
| Same exact ID and GSTINs, but outside amount threshold or different date | Compare the pair without counting as confirmed | Amount/date mismatch flagged |
| Alternate equals amount and date but same-number candidate conflicts | Do not replace evidence already in conflict | Competing linked review pointers, no repeated allocation |
| Different recipient GSTIN, or changed supplier GSTIN | Do not match | Show any corroborated candidate as review only |
| Tax total equals but amount or head composition differs | Do not infer that the full document matches | Head or taxable-base discrepancy |
| O/0, leading zeros, same value at multiple document IDs | Do not rewrite identifiers or pick a convenience match | Preserve originals and report doubt |
| Supported grouped records share source document and signature | Account for every line; split only with evidence | Balanced one-to-many or many-to-many with locators |
| Unknown amount, mismatched sign, unverified history, amendment or special source section | Do not create or infer missing data, or classify ITC eligibility | Separate issue status from match count |
| Date-matched group has excess competing values | Never greedily consume a row; cap and disclose | Explicit late review rather than overconfident matches |
