# Offline runtime

Use a trusted 64-bit Python 3.12 installation with the exact packages in requirements.txt and local private storage. Restrict the process to approved files, deny network access at the host boundary, and apply an external wall-time limit. Keep input mounts read-only where possible. Keep output in a separate private directory. No automatic network, installation, desktop recalculation or report upload occurs. The requested XLSX is sensitive and unencrypted. Protect backups and retention separately.

## Filesystem requirements

Require an existing destination directory and a fresh XLSX filename. Use regular single-link inputs, no traversal or symlinks. Each source is read as a snapshot and checked again by SHA-256 before publication. Do not use shared, synced or virtual drives. Do not put sensitive information into command arguments or filenames.

Linux requires O_TMPFILE and /proc/self/fd linking. The output directory must belong to the user and deny group and other writes. Prefer 0700. Output has mode 0600 or stricter.

Windows implementation requires a local fixed NTFS volume, a short ordinary path, no devices, reparse points, alternate streams or tilde aliases, and permission to use a process job object. The code holds ancestor handles, creates a random exclusive owner-restricted sibling file and requests non-replacing rename by handle after validation. Failure of a required primitive aborts processing. A system crash may leave a private partial file. Review and clean up only verified remnants. Never retry in place. Native Windows acceptance is pending.

## Configurable bounds

| CLI option | Default | Allowed range |
|---|---:|---:|
| --max-rows per side | 200000 | 1–400000 |
| --max-input-mib per input | 128 | 1–256 |
| --memory-mib | 6144 | 512–16384 |
| --cpu-seconds | 1200 | 10–3600 |

These limits cap resource use. They do not guarantee capacity. Linux limits address space and CPU time. Windows uses process memory and user time in a job. Output is limited to 512 MiB. The compressed report and matching records occupy memory. Watch for limits on large or very dense exports. Reconcile the entire relevant population together to preserve ambiguity and duplicates.

## Input and report formats

Monthly input accepts UTF-8 CSV, TSV, JSON or plain XLSX. Canonical fields are recipient, supplier, doc_type, invoice, date, period, taxable, igst, cgst, sgst and cess. Use valid GSTINs, ISO dates, YYYY-MM periods and signed amounts. Optional fields include id, vendor_name, gross and section. JSON accepts an array or an object with rows and optional role and period. Only supported B2B and CDNR portal structures can be adapted. No automatic downloads. A supplied mapping JSON may specify books and two_b objects with sheet and columns. Use only reviewed mappings. Default 200,000 records and maximum 100 recipients per monthly source. Blank amounts need review. The audit report contains selected fields, mappings and input hashes. The numbered report has selected identifiers, names, dates and amounts. Never export these values as unescaped CSV.

The monthly CLI uses a four-sheet streaming layout above 10,000 records on either side, or with --large-layout. This takes precedence over --audit-layout. Review shows group identifiers, statuses, reasons, signed amounts and differences. Books and 2B show individual source rows with group references. Controls shows known sums, counts, residuals and missing-value counts. Single-row links and differences use generated formulas. Split amounts are aggregated by the matching engine. This compact format omits the numbered lookup columns and audit mapping tab. Regenerate after edits.

Supported XLSX inputs use UTF-8 OOXML with at most 32 parts, a 200-fold compression ratio, up to 512 MiB expanded depending on row limits and mode, up to 12 worksheets, 256 columns and 2048 characters per input value. Monthly worksheet area defaults to 6.4 million rectangular positions. Simple mode caps area at 3 million positions. Blank regions count toward the limit. Plain exports, passive filter/print references and bounded merged headers are supported. Macros, links, unsupported relationships, hidden rows or sheets, comments, complex formatting extensions and unsupported parts can cause rejection.

Formulas in input are blocked by default. Only when explicitly authorized and the cached results have been verified independently, --cached-arithmetic permits a narrow subset of local arithmetic expressions with existing numeric caches. It reads cached numbers without evaluating or copying formulas. Functions, shared formulas and external references remain blocked. A cached number can be stale or false. Prefer a reviewed values-only export when in doubt.
