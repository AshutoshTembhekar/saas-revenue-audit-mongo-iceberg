# Case Study: Reconciling Mutable Billing Ledgers Against Immutable Iceberg Snapshots (`close_2026_12`)

## Context
During month-end close, SaaS finance teams must verify that subscription events, invoices, payouts, and credit notes align under **ASC 606**—and prove that no billing records were silently altered after close.

## Challenge
Operational NoSQL billing stores like **MongoDB** are engineered for transactional speed, not historical time-travel or immutable audit trails. Standard point-in-time queries miss silent updates (`version 2` mutations), leaving manual spreadsheet reconciliations vulnerable to revenue leakage and cut-off errors.

## Approach
1. **Ingest & Snapshot:** Extracted 2,500 subscriptions, 2,475 invoices, 2,439 payouts, and 16 credit notes from **MongoDB 7** into **Apache Iceberg** tables via **PyIceberg**, **PyArrow**, and a SQLite `SqlCatalog`.
2. **Tagging & Time-Travel:** Tagged the month-end close state as `month_end_close`, so later changes can be compared against the frozen close state with a snapshot diff.
3. **Automated Audit Rules:** Implemented five reconciliation checks covering zombie trials, proration misses, uncollected renewals, ASC 606 cut-off errors (`4000` vs. `2400`), and post-close edits.
4. **CI & Reproducibility:** Containerized the runner with **Docker** and wired **GitHub Actions CI** to spin up a live MongoDB 7 service container and run 7 `pytest` verification checks on every push.

## Results
*All figures come from a synthetic ledger with deliberately planted anomalies.*

| Anomaly Class | Count | Quantified Exposure |
| :--- | :---: | :---: |
| ASC 606 cut-off errors (`4000` vs. `2400`) | 12 | $17,880 |
| Zombie trials (unbilled list-price exposure) | 25 | $14,512 |
| Uncollected renewals | 36 | $14,251 |
| Proration misses | 30 | $2,395 |
| Post-close invoice edits (`version 2`) | 5 | Flagged by the `version > 1` check |
| **Total Quantified Exposure** | **5 / 5 classes** | **$49,038** |

- **100% manifest reconciliation:** the detected counts match the manifest for all 5 planted anomaly classes.
- **$229.45** in contra-revenue credit notes (`4300`) tracked separately for context.
- **7/7 `pytest` checks passing** automatically in GitHub Actions CI.

## Key Takeaway
Pairing transactional billing stores with immutable **Apache Iceberg** snapshots transforms month-end close auditing from a reactive spreadsheet exercise into a reproducible, CI-verified control.