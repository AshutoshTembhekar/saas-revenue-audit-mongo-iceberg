"""Run SaaS revenue leakage checks against Apache Iceberg ledger tables."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd
from pyiceberg.catalog.sql import SqlCatalog

PLAN_PRICES: dict[str, dict[str, float]] = {
    "starter": {"monthly": 49.0, "annual": 490.0},
    "pro": {"monthly": 149.0, "annual": 1490.0},
    "enterprise": {"monthly": 499.0, "annual": 4990.0},
}


def get_catalog(warehouse_dir: Path) -> SqlCatalog:
    resolved_dir = warehouse_dir.resolve()
    db_path = resolved_dir / "catalog.db"
    return SqlCatalog(
        "local",
        **{
            "uri": f"sqlite:///{db_path.as_posix()}",
            "warehouse": resolved_dir.as_posix(),
        },
    )


def load_table_df(catalog: SqlCatalog, namespace: str, name: str) -> pd.DataFrame:
    table = catalog.load_table(f"{namespace}.{name}")
    return table.scan().to_pandas()


def run_checks(
    warehouse_dir: Path,
    namespace: str,
    close_date: str,
    manifest_path: Path | None,
) -> dict[str, Any]:
    catalog = get_catalog(warehouse_dir)

    subs = load_table_df(catalog, namespace, "subscriptions")
    invoices = load_table_df(catalog, namespace, "invoices")
    credit_notes = load_table_df(catalog, namespace, "credit_notes")
    payouts = load_table_df(catalog, namespace, "payouts")

    invoice_sub_ids = set(invoices["subscription_id"].dropna())
    paid_invoice_ids = set(payouts["invoice_id"].dropna())

    # 1. Zombie trials: active entitlement/trial past trial_end_date with no invoice
    zombie_mask = (
        (subs["status"] == "trialing")
        & (subs["has_active_usage"].fillna(False))
        & (subs["trial_end_date"].fillna("") < close_date)
        & (~subs["subscription_id"].isin(invoice_sub_ids))
    )
    zombie_df = subs[zombie_mask]

    zombie_exposure = 0.0
    for _, row in zombie_df.iterrows():
        plan = str(row.get("plan_id", "starter")).lower()
        cycle = str(row.get("billing_cycle", "monthly")).lower()
        # Invoices bill the flat plan price (seats are an entitlement, not a price
        # multiplier), so exposure is one plan price per unbilled subscription.
        unit_price = PLAN_PRICES.get(plan, PLAN_PRICES["starter"]).get(cycle, 49.0)
        zombie_exposure += unit_price

    # 2. Proration misses: negative proration adjustments carried from invoice line_items
    proration_df = invoices[invoices["proration_amount"].fillna(0.0) < 0]

    # 3. Uncollected renewals: open invoices with no settlement payout
    uncollected_mask = (invoices["status"] == "open") & (
        ~invoices["invoice_id"].isin(paid_invoice_ids)
    )
    uncollected_df = invoices[uncollected_mask]

    # 4. ASC 606 cut-off errors: annual subscriptions booked to 4000 instead of 2400
    sub_cycles = subs.set_index("subscription_id")["billing_cycle"].to_dict()
    inv_cycles = invoices["subscription_id"].map(sub_cycles)
    cutoff_mask = (inv_cycles == "annual") & (invoices["account_code"] == "4000")
    cutoff_df = invoices[cutoff_mask]

    # 5. Post-close edits: mutated or voided after close
    post_close_mask = invoices["post_close_mutation"].fillna(False) | (
        invoices["version"].fillna(1) > 1
    )
    post_close_df = invoices[post_close_mask]

    # Credit notes summary (contra-revenue 4300)
    cn_total = float(credit_notes["amount"].fillna(0.0).sum()) if not credit_notes.empty else 0.0

    findings = {
        "zombie_trials": {
            "count": int(len(zombie_df)),
            "amount": round(zombie_exposure, 2),
            "ids": zombie_df["subscription_id"].tolist(),
        },
        "proration_misses": {
            "count": int(len(proration_df)),
            "amount": round(abs(float(proration_df["proration_amount"].fillna(0.0).sum())), 2),
        },
        "uncollected_renewals": {
            "count": int(len(uncollected_df)),
            "amount": round(float(uncollected_df["total_amount"].fillna(0.0).sum()), 2),
        },
        "asc606_cutoff_errors": {
            "count": int(len(cutoff_df)),
            "amount": round(float(cutoff_df["total_amount"].fillna(0.0).sum()), 2),
        },
        "post_close_edits": {
            "count": int(len(post_close_df)),
            "ids": post_close_df["invoice_id"].tolist(),
        },
        "credit_notes_total": {
            "count": int(len(credit_notes)),
            "amount": round(cn_total, 2),
        },
    }

    reconciliation: dict[str, Any] = {}
    if manifest_path and manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected = manifest.get("anomaly_counts", {})
        for key, exp_count in expected.items():
            actual_count = findings.get(key, {}).get("count", 0)
            reconciliation[key] = {
                "expected": exp_count,
                "actual": actual_count,
                "match": exp_count == actual_count,
            }

    return {
        "close_date": close_date,
        "namespace": namespace,
        "table_counts": {
            "subscriptions": int(len(subs)),
            "invoices": int(len(invoices)),
            "credit_notes": int(len(credit_notes)),
            "payouts": int(len(payouts)),
        },
        "findings": findings,
        "manifest_reconciliation": reconciliation,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run SaaS revenue audit checks on Iceberg.")
    parser.add_argument("--warehouse", default="data/iceberg_warehouse")
    parser.add_argument("--namespace", default="revenue_audit")
    parser.add_argument("--close-date", default="2026-12-31")
    parser.add_argument("--manifest", default="audit_manifest.json")
    parser.add_argument("--out", default="audit_report.json")
    args = parser.parse_args()

    manifest_path = Path(args.manifest) if args.manifest else None
    report = run_checks(
        warehouse_dir=Path(args.warehouse),
        namespace=args.namespace,
        close_date=args.close_date,
        manifest_path=manifest_path,
    )

    Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")

    summary_rows = [
        {
            "check": k,
            "count": v["count"],
            "amount": v.get("amount", ""),
            "manifest_match": report["manifest_reconciliation"].get(k, {}).get("match", ""),
        }
        for k, v in report["findings"].items()
    ]
    print(pd.DataFrame(summary_rows).to_string(index=False))
    print(f"\nSaved {args.out}")


if __name__ == "__main__":
    main()