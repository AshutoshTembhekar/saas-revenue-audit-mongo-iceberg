"""Seed MongoDB with a SaaS Revenue Audit ledger and planted leakage anomalies."""

from __future__ import annotations

import argparse
import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from pymongo import MongoClient


PLANS = {
    "starter": {"monthly": 49.0, "annual": 490.0, "seats": 5},
    "pro": {"monthly": 149.0, "annual": 1490.0, "seats": 25},
    "enterprise": {"monthly": 499.0, "annual": 4990.0, "seats": 100},
}


def iso_date(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


def load_baseline_customers(
    count: int, rng: random.Random, hf_file: str | None
) -> list[dict[str, Any]]:
    """Load customer/plan priors from a Hugging Face export if given, else synthesize."""
    customers: list[dict[str, Any]] = []

    if hf_file:
        path = Path(hf_file)
        df = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
        plan_keys = list(PLANS.keys())
        for idx in range(count):
            row = df.iloc[idx % len(df)]
            plan_id = plan_keys[idx % len(plan_keys)]
            billing_cycle = "annual" if idx % 4 == 0 else "monthly"
            tenure_months = int(abs(hash(str(row.to_dict()))) % 12) + 1
            customers.append(
                {
                    "customer_id": f"cust_{idx + 1:05d}",
                    "plan_id": plan_id,
                    "billing_cycle": billing_cycle,
                    "tenure_months": tenure_months,
                }
            )
        return customers

    plan_weights = [("starter", 0.50), ("pro", 0.35), ("enterprise", 0.15)]
    plans, weights = zip(*plan_weights)
    for idx in range(count):
        plan_id = rng.choices(plans, weights=weights, k=1)[0]
        billing_cycle = "annual" if rng.random() < 0.25 else "monthly"
        tenure_months = rng.randint(1, 12)
        customers.append(
            {
                "customer_id": f"cust_{idx + 1:05d}",
                "plan_id": plan_id,
                "billing_cycle": billing_cycle,
                "tenure_months": tenure_months,
            }
        )
    return customers


def build_ledger(
    sub_count: int,
    seed: int,
    close_date: datetime,
    hf_file: str | None,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    rng = random.Random(seed)
    close_batch_id = f"close_{close_date.strftime('%Y_%m')}"

    subscriptions: list[dict[str, Any]] = []
    invoices: list[dict[str, Any]] = []
    credit_notes: list[dict[str, Any]] = []
    payouts: list[dict[str, Any]] = []

    manifest: dict[str, list[str]] = {
        "zombie_trials": [],
        "proration_misses": [],
        "uncollected_renewals": [],
        "asc606_cutoff_errors": [],
        "post_close_edits": [],
    }

    customers = load_baseline_customers(sub_count, rng, hf_file)

    for i, cust in enumerate(customers):
        sub_id = f"sub_{i + 1:05d}"
        plan_id = cust["plan_id"]
        cycle = cust["billing_cycle"]
        plan_cfg = PLANS[plan_id]
        base_amount = plan_cfg[cycle]

        start_dt = close_date - timedelta(days=30 * cust["tenure_months"])
        end_dt = close_date + timedelta(days=30 if cycle == "monthly" else 335)

        # 1. Planted anomaly: Zombie trials (active entitlement, no invoice)
        if i % 100 == 0:
            subscriptions.append(
                {
                    "subscription_id": sub_id,
                    "customer_id": cust["customer_id"],
                    "plan_id": plan_id,
                    "billing_cycle": cycle,
                    "status": "trialing",
                    "seats": plan_cfg["seats"],
                    "trial_end_date": iso_date(close_date - timedelta(days=14)),
                    "current_period_start": iso_date(start_dt),
                    "current_period_end": iso_date(end_dt),
                    "has_active_usage": True,
                    "close_batch_id": close_batch_id,
                }
            )
            manifest["zombie_trials"].append(sub_id)
            continue

        status = "active"
        subscriptions.append(
            {
                "subscription_id": sub_id,
                "customer_id": cust["customer_id"],
                "plan_id": plan_id,
                "billing_cycle": cycle,
                "status": status,
                "seats": plan_cfg["seats"],
                "trial_end_date": iso_date(start_dt + timedelta(days=14)),
                "current_period_start": iso_date(start_dt),
                "current_period_end": iso_date(end_dt),
                "has_active_usage": True,
                "close_batch_id": close_batch_id,
            }
        )

        inv_id = f"inv_{i + 1:05d}"
        proration_amount = 0.0
        account_code = "2400" if cycle == "annual" else "4000"
        inv_status = "paid"

        # 2. Planted anomaly: Proration underbilling on upgrades
        if i % 80 == 1 and plan_id != "enterprise":
            proration_amount = -round(base_amount * 0.25, 2)
            manifest["proration_misses"].append(inv_id)

        # 4. Planted anomaly: ASC 606 cut-off error (annual upfront booked to 4000)
        if cycle == "annual" and i % 40 == 0:
            account_code = "4000"
            manifest["asc606_cutoff_errors"].append(inv_id)

        # 3. Planted anomaly: Uncollected renewals / dunning gaps
        is_uncollected = i % 70 == 2
        if is_uncollected:
            inv_status = "open"
            manifest["uncollected_renewals"].append(inv_id)

        total_amount = round(base_amount + proration_amount, 2)
        issue_dt = close_date - timedelta(days=rng.randint(5, 45))

        invoice_doc = {
            "invoice_id": inv_id,
            "subscription_id": sub_id,
            "customer_id": cust["customer_id"],
            "issue_date": iso_date(issue_dt),
            "due_date": iso_date(issue_dt + timedelta(days=15)),
            "service_period_start": iso_date(start_dt),
            "service_period_end": iso_date(end_dt),
            "line_items": [
                {
                    "type": "base_plan",
                    "plan_amount": base_amount,
                    "proration_amount": proration_amount,
                    "discount_amount": 0.0,
                }
            ],
            "total_amount": total_amount,
            "account_code": account_code,
            "status": inv_status,
            "version": 1,
            "close_batch_id": close_batch_id,
            "updated_at": issue_dt.isoformat(),
        }
        invoices.append(invoice_doc)

        if not is_uncollected:
            fee = round(total_amount * 0.029 + 0.30, 2)
            net_settled = round(total_amount - fee, 2)
            payouts.append(
                {
                    "payout_id": f"po_{i + 1:05d}",
                    "invoice_id": inv_id,
                    "gateway_txn_id": f"txn_{uuid.uuid4().hex[:12]}",
                    "gross_amount": total_amount,
                    "gateway_fee": fee,
                    "net_settled": net_settled,
                    "settlement_date": iso_date(issue_dt + timedelta(days=2)),
                    "account_code": "1000",
                    "clearing_account": "1010",
                    "close_batch_id": close_batch_id,
                }
            )

        if i % 120 == 0:
            credit_notes.append(
                {
                    "credit_note_id": f"cn_{i + 1:05d}",
                    "invoice_id": inv_id,
                    "reason": "sla_credit",
                    "amount": round(total_amount * 0.05, 2),
                    "account_code": "4300",
                    "offset_account": "1200",
                    "issued_at": iso_date(close_date - timedelta(days=3)),
                    "close_batch_id": close_batch_id,
                }
            )

    # 5. Planted anomaly: Retroactive post-close invoice edits (for Iceberg diffing)
    for inv in invoices[:25]:
        if int(inv["invoice_id"].split("_")[1]) % 5 == 0:
            inv["status"] = "void"
            inv["total_amount"] = 0.0
            inv["version"] = 2
            inv["post_close_mutation"] = True
            inv["updated_at"] = (close_date + timedelta(days=2)).isoformat()
            manifest["post_close_edits"].append(inv["invoice_id"])

    collections = {
        "subscriptions": subscriptions,
        "invoices": invoices,
        "credit_notes": credit_notes,
        "payouts": payouts,
    }
    summary = {
        "close_batch_id": close_batch_id,
        "counts": {k: len(v) for k, v in collections.items()},
        "anomaly_counts": {k: len(v) for k, v in manifest.items()},
        "manifest": manifest,
    }
    return collections, summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed MongoDB SaaS Revenue Audit data.")
    parser.add_argument("--mongo-uri", default="mongodb://localhost:27017")
    parser.add_argument("--db-name", default="saas_revenue_audit")
    parser.add_argument("--subscriptions", type=int, default=2500)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--close-date", default="2026-12-31")
    parser.add_argument("--hf-file", default=None, help="Optional local CSV/Parquet from Hugging Face")
    parser.add_argument("--manifest-out", default="audit_manifest.json")
    args = parser.parse_args()

    close_dt = datetime.strptime(args.close_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    collections, summary = build_ledger(
        sub_count=args.subscriptions,
        seed=args.seed,
        close_date=close_dt,
        hf_file=args.hf_file,
    )

    client = MongoClient(args.mongo_uri)
    db = client[args.db_name]

    for name, docs in collections.items():
        col = db[name]
        col.drop()
        if docs:
            col.insert_many(docs)

    Path(args.manifest_out).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "manifest"}, indent=2))


if __name__ == "__main__":
    main()