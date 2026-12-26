# GSTR-2B Reconciliation AI Skill

**Less time matching invoices. More time reviewing what matters.**

A privacy-focused reconciliation skill for Chartered Accountants, GST professionals and finance teams. Compare your ITC Register with GSTR-2B, identify differences, and generate a traceable Excel working paper — without changing your original files.

> **Public preview** · Local processing · Synthetic-tested at 400,000 records per run

## Why this skill?

A simple lookup often misses legitimate matches when invoice numbers, vendor descriptions, dates or posting periods differ. Equally, a high match percentage means little if incorrect matches slip through.

This skill combines AI-guided workflows with a deterministic Python matching engine, helping you identify supported matches and isolate exceptions that need professional review.

## What you get

| Feature | What it helps you do |
| --- | --- |
| 🧾 **Intelligent invoice matching** | Compare recipient and supplier GSTINs, invoice numbers, dates, document types and signed values. |
| 🔄 **Alternate matching** | Identify supported links when invoice numbers differ, retaining the original identifiers and evidence. |
| 🧮 **Tax-head reconciliation** | Compare taxable value, IGST, CGST, SGST and cess separately rather than relying on total tax alone. |
| 🔍 **Exceptions that matter** | Find invoices missing from either source, amount/date differences, duplicate candidates and ambiguous records. |
| 📅 **Period-aware review** | Distinguish invoice dates from booking and GSTR-2B periods; surface timing differences and amendment or RCM cases for review. |
| 📊 **Excel-ready working** | Generate a separate reconciliation workbook with comparison IDs, reasons, differences and controls. |
| 🔐 **Privacy by design** | Process supplied files locally; no automatic portal access, upload or modification of originals. |

**Precision over forced matches.** A differing vendor GSTIN, conflicting tax heads or competing potential matches are flagged for review rather than silently accepted. The default automatic amount tolerance is ₹5 inclusive, subject to the identity, tax-head and total-value checks.

## How it works

1. Export your ITC Register and GSTR-2B data.
2. Supply the relevant files to the skill in a trusted local environment.
3. The matching engine compares both source populations and records supported links.
4. Open the new Excel report, review exceptions and resolve differences with source evidence.

```text
ITC Register  ──┐
                ├── Reconciliation engine ──► New Excel working
GSTR-2B       ──┘                             ├── Matches
                                              ├── Differences
                                              ├── Missing invoices
                                              └── Control totals
```

### A simple example

The following is illustrative and uses synthetic values only.

| ITCR invoice | GSTR-2B invoice | ITCR IGST | 2B IGST | Outcome* |
| --- | --- | ---: | ---: | --- |
| INV-001 | INV-001 | ₹1,800 | ₹1,800 | Matched |
| INV-002 | INV-002 | ₹900 | ₹898 | Almost matched |
| INV-003 | INV-003 | ₹1,000 | ₹850 | Amount mismatch |
| INV-004 | — | ₹450 | — | Only in register |
| — | INV-005 | — | ₹720 | Only in 2B |

*Assumes all other required matching evidence is consistent. A numeric difference by itself does not establish a match or ITC eligibility.*

## Built for real reconciliation volumes

Three synthetic acceptance runs each used **200,000 ITC Register records and 200,000 GSTR-2B records**:

- CSV forward reconciliation
- CSV reverse reconciliation
- XLSX register versus CSV statement

All three passed source count, allocation uniqueness, expected classifications, input integrity and individual tax-head control checks. Source control residuals were zero. The smaller 2,000-scenario matching suite and additional privacy, hard-case and cross-period tests also passed.

Results describe the tested synthetic populations, not a guarantee for every real-world export.

## Get started

This is an AI-agent skill and Python reconciliation engine, not a hosted GST portal service. Read [SKILL.md](SKILL.md) for the workflow and [runtime requirements](references/runtime.md) before using it.

### 1. Get the source

Use **Code → Download ZIP** on this repository, or clone it:

```bash
git clone https://github.com/kpratic79-ui/GSTR-2B-Reco-Skill.git
cd GSTR-2B-Reco-Skill
```

### 2. Prepare a trusted local environment

Use a trusted 64-bit Python 3.12 installation with the pinned packages in [requirements.txt](requirements.txt). Provision the dependencies in an isolated environment before processing any sensitive data. Use a private local input directory and a separate private output directory; keep network access disabled during reconciliation.

Follow the [runtime requirements](references/runtime.md) for supported files, resource limits and filesystem protections.

### 3. Run a reconciliation

For separate monthly files:

```bash
python3 -I -B scripts/reconcile.py --books register.csv --two-b statement.json --output private/new.xlsx
```

For a combined workbook with explicitly selected sheets:

```bash
python3 -I -B scripts/workbook_reco.py --workbook source.xlsx --register ITCR --two-b Statement --output private/new.xlsx
```

These are illustrative filenames. The destination directory must already exist, and the output filename must be new. Monthly input supports CSV, TSV, JSON and supported plain XLSX exports. The compact large-volume report contains Review, Books, 2B and Controls sheets.

If using a compatible local AI-agent workflow, point it to [SKILL.md](SKILL.md) and explicitly authorize only the required inputs and output location.

## Output and privacy

- A new Excel file is generated; the source files remain unchanged.
- Source rows and amounts are traceable, with unmatched and ambiguous items retained for review.
- No automatic external upload, GST portal access, or filing.
- The generated workbook is sensitive and unencrypted. Keep it in private storage.
- Do not upload client invoices, GSTINs, registers or reconciliation reports to GitHub issues. Use synthetic examples for feedback.

## Documentation

| Guide | Contents |
| --- | --- |
| [Skill instructions](SKILL.md) | Entry points and safe workflow |
| [Matching methodology](references/reconciliation-method.md) | Matching order, tolerance, allocation and controls |
| [Monthly working layout](references/numbered-working.md) | Reconciliation fields and comparison codes |
| [Combined workbook layout](references/simple-workbook-reco.md) | Existing workbook and sheet workflow |
| [Cross-period matching](references/cross-period-matching.md) | Timing and historical evidence |
| [Edge cases](references/edge-case-matrix.md) | Difficult matches and review scenarios |
| [Runtime requirements](references/runtime.md) | File formats, privacy boundaries and resource limits |

## Technical validation and compatibility

The Linux build passed the synthetic suites below. Native Windows filesystem and Excel recalculation/visual compatibility are still pending, so use only synthetic data on those platforms until independently verified. The compact layout applies above 10,000 rows per side; the combined-workbook path has separate limits. This is a public preview, not a fully validated production release.

Run tests in an isolated, trusted directory with pinned dependencies:

```bash
python3 -B scripts/validate_synthetic.py
python3 -B scripts/test_cross_period.py
python3 -B scripts/test_review_decisions.py
python3 -B scripts/verify_hard_cases.py
python3 -B scripts/test_numbered_reco.py
python3 -B scripts/test_privacy.py
python3 -B scripts/test_portable.py
python3 -B scripts/test_workbook_reco.py
python3 -B scripts/verify_vendor_workbook.py
python3 -B scripts/verify_cloud_scope.py
python3 -B scripts/stress_bidirectional.py --rows 80
python3 -B scripts/stress_bidirectional.py --rows 200000
```

The stress harness generates temporary synthetic CSV files, executes the CLI in both directions and checks source integrity, statuses, allocations and controls. Allow several minutes for full runs. Do not disable assertions or run test harnesses on client paths. Windows acceptance requires the additional filesystem and native Excel checks detailed in [runtime requirements](references/runtime.md); the Linux-only privacy test is not a Windows acceptance test.

## Feedback welcome

Have a difficult invoice-matching scenario, a useful suggestion, or a format that deserves better support? Share a synthetic example through the repository's Issues tab.

**Let’s embrace technology to make tax compliance smarter, simpler and more efficient.**

*This skill assists reconciliation and review; it does not determine statutory ITC eligibility or replace professional judgment. Review the working and supporting evidence before taking any compliance action.*
