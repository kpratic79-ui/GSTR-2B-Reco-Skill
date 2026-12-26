# GSTR-2B & ITC Register Reconciliation Skill

See SKILL.md for entry points and references/runtime.md for supported input, privacy boundaries and limits. Public preview: local processing only. No automatic installation or updates. Not a filing or eligibility determination. Windows and native Excel verification remain pending; use only synthetic data on those platforms until verified.

Run these synthetic checks in an isolated, trusted test directory with the pinned dependencies. They require no client inputs. Temporary test fixtures are synthetic only.

    python3 -B scripts/validate_synthetic.py
    python3 -B scripts/test_cross_period.py
    python3 -B scripts/test_review_decisions.py
    python3 -B scripts/verify_hard_cases.py
    python3 -B scripts/test_numbered_reco.py
    python3 -B scripts/test_privacy.py

A passing run covers the exercised cases only. Recheck native Excel calculation separately using synthetic data. Never run the test harness on client paths.

## Compatibility and acceptance

The Windows backend is implemented but awaits native testing. Before live use on Windows, use a trusted 64-bit Python 3.12 environment with local fixed NTFS storage. Replace python3 with the approved interpreter. Run the cross-platform checks below and the checks above except the Linux-only test_privacy.py. Confirm native ACLs, junction rejection, no-replacement behavior, filesystem failure cleanup and Excel formula recalculation on synthetic records. Do not enable macros or live links.

    python3 -B scripts/test_portable.py
    python3 -B scripts/test_workbook_reco.py
    python3 -B scripts/verify_vendor_workbook.py
    python3 -B scripts/verify_cloud_scope.py
    python3 -B scripts/stress_bidirectional.py --rows 80
    python3 -B scripts/stress_bidirectional.py --rows 200000

The stress harness generates two temporary synthetic CSV files and runs the actual CLI twice with source roles exchanged. It checks source hashes, statuses, allocation uniqueness, row counts, tax heads and workbook controls. It removes the synthetic directory at normal exit. Use private temporary storage and allow several minutes for the full run. Do not disable Python assertions. Results are printed to the terminal only.

## Tested scale (synthetic data only)

The reviewed cloud build passed three runs with 200,000 register and 200,000 statement records per run: CSV forward, CSV reverse, and XLSX register versus CSV statement. Source control residuals were zero, and allocation uniqueness and source hashes were checked. Native Windows/Excel and the latest local-package parity remain unverified. Large reports use a compact four-sheet layout. Use only authorized inputs and review the exceptions before relying on the results.
