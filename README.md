# SaaS Revenue Leakage and Close-Integrity Audit (MongoDB + Apache Iceberg)

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
![MongoDB](https://img.shields.io/badge/MongoDB-7-47A248?logo=mongodb&logoColor=white)
![Apache Iceberg](https://img.shields.io/badge/Apache_Iceberg-PyIceberg-2D7FF9)
![Tests](https://img.shields.io/badge/pytest-7_passing-0A9EDC?logo=pytest&logoColor=white)
![CI](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?logo=githubactions&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-image-2496ED?logo=docker&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Live Scorecard](https://img.shields.io/badge/Live_Audit_Scorecard-open-58a6ff)](https://ashutoshtembhekar.github.io/saas-revenue-audit-mongo-iceberg/)

An automated revenue audit for the period close **`close_2026_12`**. It loads SaaS billing data from **MongoDB**, snapshots it into immutable **Apache Iceberg** tables (`PyIceberg` + `PyArrow`), runs five revenue-leakage and ASC 606 checks, and reconciles the findings against a ground-truth manifest with **pytest** and **GitHub Actions**.

> [!NOTE]
> **The ledger is synthetic.** `scripts/seed_mongo_saas.py` generates the billing data and deliberately plants five kinds of anomaly, then writes down exactly which records it corrupted (`audit_manifest.json`). A passing reconciliation therefore shows that the checks recover what was planted. It is not an accuracy claim about real-world data.

> [!IMPORTANT]
> **Result:** all five planted anomaly classes are found, with counts matching the manifest exactly (7 of 7 tests pass). Quantified exposure is **$49,038.00**: $34,526.00 of direct invoice and cut-off leakage, plus $14,512.00 of unbilled trial usage.

> [!TIP]
> **Live audit scorecard.** [Open the static dashboard](https://ashutoshtembhekar.github.io/saas-revenue-audit-mongo-iceberg/) to see the quantified exposure, the five-check scorecard and the reconciliation result in one page. It is a single file, [`docs/index.html`](docs/index.html), with no build step. The figures are copied from `audit_report.json` for `close_2026_12`, so update the page if you re-run the audit with different data.
>
> [<img src="docs/revenue_audit_dashboard.png" alt="Revenue audit dashboard showing $49,038 total quantified exposure, 5 of 5 manifest matches, an exposure breakdown by check and the audit scorecard table" width="760">](https://ashutoshtembhekar.github.io/saas-revenue-audit-mongo-iceberg/)
>
> *Click the screenshot to open the live page. It shows $49,038 of quantified exposure, a 5 of 5 reconciliation match and the full scorecard. The data is synthetic.*

```mermaid
flowchart LR
    R[("audit_report.json")] -->|figures copied| H["docs/index.html"]
    H --> K["4 KPI cards<br/>exposure, ledger volume,<br/>reconciliation, baseline tag"]
    H --> B["Exposure breakdown bars"]
    H --> T["Audit scorecard table"]
    H --> D["Synthetic data disclaimer"]
    H -->|GitHub Pages from /docs| L["Live scorecard"]
```

> [!TIP]
> **Read the story behind the audit.** Three short documents explain the project for different readers. All figures come from the synthetic ledger.
>
> | Document | Best for | What it covers |
> | :--- | :--- | :--- |
> | [Case study](CASE_STUDY.md) | Engineers and finance reviewers | Context, challenge, approach and the full `close_2026_12` results table |
> | [Success story](SUCCESS_STORY.md) | A two-minute read | The $49,038 of planted exposure the audit surfaced, and how to verify it |
> | [Slide deck](SaaS%20Revenue%20Leakage%20%26%20ASC%20606%20Close-Integrity%20Audit.pptx) | Hiring managers and finance stakeholders | 8 slides: problem, architecture, ledger scope, exposure breakdown, CI |

---

## System Architecture

```mermaid
flowchart LR
    subgraph Operational["Operational layer"]
        S["scripts/seed_mongo_saas.py<br/>4 collections + 5 planted anomalies"]
        M[("MongoDB 7<br/>saas_revenue_audit")]
        MAN[("audit_manifest.json<br/>ground truth")]
        S -->|insert documents| M
        S -->|write ground truth| MAN
    end

    subgraph Lakehouse["Immutable audit layer (Apache Iceberg)"]
        SYNC["iceberg/sync_mongo_to_iceberg.py<br/>schema casting + proration extraction"]
        CAT[("SQLite SqlCatalog<br/>catalog.db")]
        WH[("Iceberg warehouse<br/>revenue_audit tables as Parquet")]
        TAG["Snapshot tag<br/>month_end_close"]
        M -->|PyMongo extract| SYNC
        SYNC -->|PyArrow overwrite| WH
        SYNC -->|register metadata| CAT
        SYNC -->|tag baseline| TAG
    end

    subgraph Audit["Audit and verification layer"]
        CHK["audits/run_revenue_checks.py<br/>5 leakage and ASC 606 checks"]
        REP[("audit_report.json")]
        TST["tests/test_audit_checks.py<br/>pytest"]
        WH -->|table scan| CHK
        MAN -->|expected counts| CHK
        CHK -->|scorecard| REP
        REP --> TST
        MAN --> TST
    end
```

---

## What Is Planted and How It Is Caught

Each anomaly is injected by a deterministic rule in the seed script (`--seed 42`) and detected by an independent check on the Iceberg tables.

```mermaid
flowchart TD
    subgraph Planted["Seed script plants"]
        P1["Zombie trials<br/>every 100th subscription is trialing,<br/>in use, with no invoice"]
        P2["Proration misses<br/>25% under-billing on upgrades<br/>for starter and pro plans"]
        P3["Uncollected renewals<br/>invoice left open,<br/>no gateway payout created"]
        P4["ASC 606 cut-off errors<br/>annual contract booked to<br/>4000 Revenue instead of 2400 Deferred"]
        P5["Post-close edits<br/>5 early invoices voided<br/>after close, version 2"]
    end
    subgraph Checks["run_revenue_checks.py detects"]
        C1["trialing + active usage + past trial_end_date<br/>+ no invoice for the subscription"]
        C2["invoice proration_amount below zero"]
        C3["status open + no matching payout"]
        C4["annual billing cycle + account_code 4000"]
        C5["post_close_mutation flag or version above 1"]
    end
    P1 --> C1
    P2 --> C2
    P3 --> C3
    P4 --> C4
    P5 --> C5
```

---

## Audit Findings Summary (`close_2026_12`)

**Ledger volume:** 2,500 subscriptions · 2,475 invoices · 16 credit notes · 2,439 payouts

| Audit check | Count | Dollar exposure | Manifest match | What it means |
| :--- | ---: | ---: | :---: | :--- |
| **Zombie trials** | 25 | $14,512.00 | ✅ | Active usage past `trial_end_date` with no invoice generated |
| **Proration misses** | 30 | $2,395.00 | ✅ | Negative proration adjustments that under-bill upgrades |
| **Uncollected renewals** | 36 | $14,251.00 | ✅ | `open` invoices with no matching settlement in `payouts` |
| **ASC 606 cut-off errors** | 12 | $17,880.00 | ✅ | Annual contracts booked to `4000` Revenue instead of `2400` Deferred Revenue |
| **Post-close edits** | 5 | n/a | ✅ | Invoices voided after close (`version` 2, `post_close_mutation`) |
| **Credit notes (`4300`)** | 16 | $229.45 | n/a | Contra-revenue, tracked for context and not counted as leakage |

```mermaid
xychart-beta
    title "Quantified exposure by check (USD)"
    x-axis ["ASC 606 cut-off", "Zombie trials", "Uncollected", "Proration"]
    y-axis "USD" 0 --> 20000
    bar [17880, 14512, 14251, 2395]
```

> [!NOTE]
> **How zombie-trial exposure is calculated.** Each unbilled subscription is valued at its list plan price (`PLAN_PRICES`, by plan and billing cycle). The 25 zombies are 12 pro, 12 starter and 1 enterprise, 18 monthly and 7 annual. Seats are not multiplied in, because every invoice in the ledger bills the flat plan price. Direct leakage is $2,395 + $14,251 + $17,880 = **$34,526**, and adding $14,512 gives the **$49,038** total.

---

## Quickstart (PowerShell)

### 1. Set up a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt pytest
```

### 2. Start MongoDB and run the pipeline

```powershell
# Start the MongoDB 7 container and wait for its healthcheck
docker compose up -d --wait

# 1. Seed MongoDB with 2,500 subscriptions and 5 planted anomaly cohorts
python scripts\seed_mongo_saas.py --subscriptions 2500

# 2. Sync the collections to Apache Iceberg and tag the close baseline
python iceberg\sync_mongo_to_iceberg.py --tag month_end_close

# 3. Run the leakage checks and write audit_report.json
python audits\run_revenue_checks.py

# 4. Verify reconciliation against the manifest
pytest -v
```

```mermaid
flowchart LR
    A["docker compose up"] --> B["seed_mongo_saas.py"]
    B --> C["sync_mongo_to_iceberg.py --tag month_end_close"]
    C --> D["run_revenue_checks.py"]
    D --> E["pytest -v"]
    E --> F{"7 of 7 pass?"}
    F -- yes --> G["Close verified"]
    F -- no --> H["Investigate mismatch"]
```

### 3. Time-travel diff against the close baseline

Each sync overwrites the Iceberg tables with whatever MongoDB holds at that moment, and `--diff-tag` compares the current invoices with the tagged `month_end_close` snapshot. Re-running the diff straight after step 2 therefore reports **0** changes, because nothing has changed since the tag. To see it work, edit an invoice in MongoDB after the close and sync again:

```powershell
# Void one invoice in MongoDB after the close
docker exec saas-revenue-audit-mongo mongosh saas_revenue_audit --quiet --eval "db.invoices.updateOne({invoice_id:'inv_00030'},{`$set:{status:'void',total_amount:0.0}})"

# Re-sync and compare the current state with the tagged baseline
python iceberg\sync_mongo_to_iceberg.py --diff-tag month_end_close
```

Expected output:

```text
Invoices changed vs 'month_end_close': 1
invoice_id status_base status_curr  total_amount_base  total_amount_curr
 inv_00030        paid        void               49.0                0.0
```

```mermaid
sequenceDiagram
    participant Mongo as MongoDB
    participant Sync as sync_mongo_to_iceberg.py
    participant Ice as Iceberg invoices table
    Sync->>Mongo: read invoices
    Sync->>Ice: overwrite, then tag snapshot as month_end_close
    Note over Mongo: an invoice is edited after close
    Sync->>Mongo: read invoices again
    Sync->>Ice: overwrite (new snapshot)
    Sync->>Ice: scan tagged snapshot and current snapshot
    Ice-->>Sync: changed rows by invoice_id
```

> The seeded post-close edits (`inv_00005` and four others) are already in MongoDB before the first tag, so the audit check flags them through `version > 1`. The snapshot diff is for catching changes made after the baseline is locked. Only pass `--tag month_end_close` on the first sync. Tagging again with the same name moves the tag to the newest snapshot, which overwrites your baseline and makes the diff show nothing. Use a new tag name when you want a new baseline.

---

## Run in Docker

> [!TIP]
> **The repo ships a `Dockerfile` for the audit code.** It packages the scripts, the tests and the LICENSE on `python:3.12-slim`. `docker-compose.yml` is separate: it starts only MongoDB.

```mermaid
flowchart TD
    A["FROM python:3.12-slim"] --> B["ENV: no .pyc files, unbuffered output, no pip cache"]
    B --> C["WORKDIR /app"]
    C --> D["Install requirements.txt + pytest"]
    D --> E["Copy scripts/, iceberg/, audits/, tests/<br/>README.md and LICENSE"]
    E --> F["CMD: python audits/run_revenue_checks.py"]
```

Build the image:

```powershell
docker build -t saas-revenue-audit .
```

The image's default command runs the audit checks, so it needs an Iceberg warehouse to read. Iceberg records **absolute** file paths in its table metadata. A warehouse built on your Windows machine therefore cannot be read from inside the container, and the whole pipeline has to run in the container, writing to a mounted `data/` folder. With MongoDB already running from `docker compose up -d --wait`:

```powershell
docker run --rm --add-host=host.docker.internal:host-gateway -v "${PWD}/data:/app/data" saas-revenue-audit sh -c "python scripts/seed_mongo_saas.py --mongo-uri mongodb://host.docker.internal:27017 --manifest-out data/audit_manifest.json && python iceberg/sync_mongo_to_iceberg.py --mongo-uri mongodb://host.docker.internal:27017 --tag month_end_close && python audits/run_revenue_checks.py --manifest data/audit_manifest.json --out data/audit_report.json"
```

The report lands in `data/audit_report.json`, and the warehouse stays in `data/iceberg_warehouse/`. Use the PowerShell quickstart above to run `pytest`, which reads `audit_manifest.json` and `audit_report.json` from the repository root.

---

## Repository Structure

```mermaid
graph TD
    ROOT["saas-revenue-audit-mongo-iceberg/"]

    ROOT --> DC["docker-compose.yml<br/>MongoDB 7 + healthcheck"]
    ROOT --> DF["Dockerfile<br/>audit image on python:3.12-slim"]
    ROOT --> LIC["LICENSE<br/>MIT"]
    ROOT --> REQ["requirements.txt"]
    ROOT --> PYT["pyproject.toml"]
    ROOT --> RMD["README.md"]
    ROOT --> CS["CASE_STUDY.md"]
    ROOT --> SS["SUCCESS_STORY.md"]
    ROOT --> DECK["Slide deck (.pptx)<br/>8-slide overview"]
    ROOT --> GI[".gitignore and .gitattributes"]

    ROOT --> DOCS["docs/"]
    DOCS --> IDX["index.html<br/>static audit scorecard"]
    DOCS --> PNG["revenue_audit_dashboard.png<br/>README preview image"]

    ROOT --> GH[".github/workflows/"]
    GH --> CI["ci.yml<br/>MongoDB service, pipeline, pytest"]

    ROOT --> SCR["scripts/"]
    SCR --> SEED["seed_mongo_saas.py<br/>synthetic ledger generator"]

    ROOT --> ICE["iceberg/"]
    ICE --> SYNC["sync_mongo_to_iceberg.py<br/>MongoDB to Iceberg sync and tag diff"]

    ROOT --> AUD["audits/"]
    AUD --> RUN["run_revenue_checks.py<br/>leakage detection and reconciliation"]

    ROOT --> TST["tests/"]
    TST --> TFILE["test_audit_checks.py<br/>7 manifest and exposure tests"]

    ROOT --> GEN["Generated artifacts"]
    GEN --> DATA["data/iceberg_warehouse/<br/>SQLite catalog + Parquet files"]
    GEN --> MAN2["audit_manifest.json"]
    GEN --> REP2["audit_report.json"]
```

---

## Tests (`tests/test_audit_checks.py`)

```mermaid
flowchart LR
    T["pytest"] --> A["Table counts equal the manifest counts"]
    T --> B["Zombie trials reconcile"]
    T --> C["Proration misses reconcile"]
    T --> D["Uncollected renewals reconcile"]
    T --> E["ASC 606 cut-off errors reconcile"]
    T --> F["Post-close edits reconcile"]
    T --> G["Proration, uncollected and cut-off exposure above zero"]
```

The five reconciliation tests are one parametrized test, so the file contains 7 test cases in total. They compare **counts**; the manifest also holds the planted record IDs, which the tests do not yet assert.

---

## Continuous Integration (`.github/workflows/ci.yml`)

Every push and pull request runs the whole pipeline:

```mermaid
flowchart LR
    TR["Push or pull request"] --> J["Job: audit-pipeline<br/>ubuntu-latest + mongo:7 service"]
    J --> S1["Install requirements + pytest"]
    S1 --> S2["Seed the ledger"]
    S2 --> S3["Sync to Iceberg, tag month_end_close"]
    S3 --> S4["Run revenue checks"]
    S4 --> S5["pytest -v"]
    S5 --> R{"All pass?"}
    R -- yes --> OK["Green build"]
    R -- no --> FAIL["Red build"]
```

The MongoDB service container uses a `mongosh` ping healthcheck, so the seed step only starts once the database is ready.

---

## Tech Stack

```mermaid
flowchart LR
    Python["Python 3.12"] --> pymongo & pandas & pyarrow
    pyarrow --> pyiceberg
    pyiceberg --> sqlalchemy["SQLAlchemy (SQLite catalog)"]
    Python --> pytest
    Docker --> MongoDB["MongoDB 7"]
    GitHubActions["GitHub Actions"] --> pytest
```

---

## Limitations

```mermaid
flowchart TD
    L["Limitations"] --> L1["Synthetic data:<br/>reconciliation proves the checks recover planted anomalies"]
    L --> L2["Tests assert counts, not record IDs"]
    L --> L3["Zombie exposure uses list price,<br/>not negotiated or discounted rates"]
    L --> L4["Each sync overwrites the tables,<br/>so history lives only in snapshots and tags"]
    L --> L5["SQLite catalog and local warehouse,<br/>not a shared production catalog"]
```

## Next Steps

```mermaid
flowchart LR
    A["Today"] --> B["Assert planted IDs in pytest"]
    B --> C["Append to Iceberg with MERGE instead of overwrite"]
    C --> D["Generate the scorecard from audit_report.json instead of copying figures"]
    D --> E["Point the checks at a real billing export"]
```

---

## License

> [!NOTE]
> This project is released under the [MIT License](LICENSE). You are free to use, modify and distribute it, provided the copyright notice is kept. The `Dockerfile` copies the `LICENSE` into the image, so the notice travels with it.

---

## Author

**Ashutosh Tembhekar**: Data Analytics Portfolio

[GitHub](https://github.com/AshutoshTembhekar) | [LinkedIn](https://www.linkedin.com/in/ashutoshtembhekar/)