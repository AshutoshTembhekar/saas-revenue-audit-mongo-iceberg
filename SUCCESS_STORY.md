# Catching $49,038 of Planted Month-End Close Exposure in a Synthetic Ledger, with No Manual Spreadsheets

Traditional month-end billing reconciliations rely on mutable database queries—meaning a single post-close edit can silently rewrite revenue history. To solve this, I built an automated audit pipeline pairing **MongoDB 7** with **Apache Iceberg** snapshots (`month_end_close` tag).

Across a synthetic `close_2026_12` ledger of **2,500 subscriptions**, **2,475 invoices**, **2,439 payouts**, and **16 credit notes**, the pipeline detected **5 out of 5 planted anomaly classes** with detected counts matching the manifest exactly:

- **$34,526** in direct invoice and ASC 606 cut-off leakage (`4000` vs. `2400`)
- **$14,512** in unbilled zombie trial exposure
- **5 post-close invoice edits** flagged by the audit's `version > 1` check (`version 2` records), with the tagged `month_end_close` snapshot available to diff any later change
- **$229.45** in contra-revenue credit notes (`4300`) tracked for context

Backed by **Docker**, **GitHub Actions CI** (spinning up a live MongoDB 7 service container), and a **7/7 `pytest` suite**, anyone can clone the repo, run the audit, and verify every dollar.

- **GitHub Repo:** https://github.com/AshutoshTembhekar/saas-revenue-audit-mongo-iceberg
- **Live Scorecard:** https://ashutoshtembhekar.github.io/saas-revenue-audit-mongo-iceberg/