"""Sync MongoDB SaaS Revenue Audit collections to Apache Iceberg and diff snapshots."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import pyarrow as pa
from pymongo import MongoClient
from pyiceberg.catalog.sql import SqlCatalog
from pyiceberg.exceptions import NoSuchNamespaceError, NoSuchTableError
from pyiceberg.io.pyarrow import schema_to_pyarrow
from pyiceberg.schema import Schema
from pyiceberg.types import (
    BooleanType,
    DoubleType,
    IntegerType,
    NestedField,
    StringType,
)

COLLECTIONS = ("subscriptions", "invoices", "credit_notes", "payouts")

SCHEMAS: dict[str, Schema] = {
    "subscriptions": Schema(
        NestedField(1, "subscription_id", StringType(), required=True),
        NestedField(2, "customer_id", StringType(), required=True),
        NestedField(3, "plan_id", StringType(), required=False),
        NestedField(4, "billing_cycle", StringType(), required=False),
        NestedField(5, "status", StringType(), required=False),
        NestedField(6, "seats", IntegerType(), required=False),
        NestedField(7, "trial_end_date", StringType(), required=False),
        NestedField(8, "current_period_start", StringType(), required=False),
        NestedField(9, "current_period_end", StringType(), required=False),
        NestedField(10, "has_active_usage", BooleanType(), required=False),
        NestedField(11, "close_batch_id", StringType(), required=False),
    ),
    "invoices": Schema(
        NestedField(1, "invoice_id", StringType(), required=True),
        NestedField(2, "subscription_id", StringType(), required=True),
        NestedField(3, "customer_id", StringType(), required=True),
        NestedField(4, "issue_date", StringType(), required=False),
        NestedField(5, "due_date", StringType(), required=False),
        NestedField(6, "service_period_start", StringType(), required=False),
        NestedField(7, "service_period_end", StringType(), required=False),
        NestedField(8, "total_amount", DoubleType(), required=False),
        NestedField(9, "account_code", StringType(), required=False),
        NestedField(10, "status", StringType(), required=False),
        NestedField(11, "version", IntegerType(), required=False),
        NestedField(12, "post_close_mutation", BooleanType(), required=False),
        NestedField(13, "close_batch_id", StringType(), required=False),
        NestedField(14, "updated_at", StringType(), required=False),
        NestedField(15, "proration_amount", DoubleType(), required=False),
    ),
    "credit_notes": Schema(
        NestedField(1, "credit_note_id", StringType(), required=True),
        NestedField(2, "invoice_id", StringType(), required=True),
        NestedField(3, "reason", StringType(), required=False),
        NestedField(4, "amount", DoubleType(), required=False),
        NestedField(5, "account_code", StringType(), required=False),
        NestedField(6, "offset_account", StringType(), required=False),
        NestedField(7, "issued_at", StringType(), required=False),
        NestedField(8, "close_batch_id", StringType(), required=False),
    ),
    "payouts": Schema(
        NestedField(1, "payout_id", StringType(), required=True),
        NestedField(2, "invoice_id", StringType(), required=True),
        NestedField(3, "gateway_txn_id", StringType(), required=False),
        NestedField(4, "gross_amount", DoubleType(), required=False),
        NestedField(5, "gateway_fee", DoubleType(), required=False),
        NestedField(6, "net_settled", DoubleType(), required=False),
        NestedField(7, "settlement_date", StringType(), required=False),
        NestedField(8, "account_code", StringType(), required=False),
        NestedField(9, "clearing_account", StringType(), required=False),
        NestedField(10, "close_batch_id", StringType(), required=False),
    ),
}


def get_catalog(warehouse_dir: Path) -> SqlCatalog:
    resolved_dir = warehouse_dir.resolve()
    resolved_dir.mkdir(parents=True, exist_ok=True)
    db_path = resolved_dir / "catalog.db"
    return SqlCatalog(
        "local",
        **{
            "uri": f"sqlite:///{db_path.as_posix()}",
            "warehouse": resolved_dir.as_posix(),
        },
    )


def normalize_docs(name: str, docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for doc in docs:
        row = {k: v for k, v in doc.items() if k != "_id"}
        if name == "invoices":
            line_items = row.pop("line_items", None) or []
            proration_total = sum(
                float(item.get("proration_amount", 0.0) or 0.0) for item in line_items
            )
            row["proration_amount"] = proration_total
            row.setdefault("post_close_mutation", False)
            row.setdefault("version", 1)
        rows.append(row)
    return rows


def ensure_table(catalog: SqlCatalog, namespace: str, name: str):
    try:
        catalog.load_namespace_properties(namespace)
    except NoSuchNamespaceError:
        catalog.create_namespace(namespace)

    identifier = f"{namespace}.{name}"
    try:
        return catalog.load_table(identifier)
    except NoSuchTableError:
        return catalog.create_table(identifier, schema=SCHEMAS[name])


def sync_collections(
    mongo_uri: str,
    db_name: str,
    namespace: str,
    warehouse_dir: Path,
    tag_name: str | None,
) -> None:
    client = MongoClient(mongo_uri)
    db = client[db_name]
    catalog = get_catalog(warehouse_dir)

    for name in COLLECTIONS:
        raw_docs = list(db[name].find({}))
        rows = normalize_docs(name, raw_docs)
        table = ensure_table(catalog, namespace, name)

        if rows:
            pa_schema = schema_to_pyarrow(table.schema())
            arrow_table = pa.Table.from_pylist(rows, schema=pa_schema)
            table.overwrite(arrow_table)
            if tag_name and table.current_snapshot() is not None:
                snap_id = table.current_snapshot().snapshot_id
                table.manage_snapshots().create_tag(snap_id, tag_name).commit()
                print(
                    f"[{namespace}.{name}] rows={len(rows)} snapshot={snap_id} tag={tag_name}"
                )
        else:
            print(f"[{namespace}.{name}] rows=0 (skipped)")


def diff_invoices_by_tag(
    warehouse_dir: Path, namespace: str, baseline_tag: str
) -> None:
    catalog = get_catalog(warehouse_dir)
    table = catalog.load_table(f"{namespace}.invoices")
    snap = table.snapshot_by_name(baseline_tag)
    if snap is None:
        print(f"Tag '{baseline_tag}' not found on {namespace}.invoices")
        return

    base_df = table.scan(snapshot_id=snap.snapshot_id).to_pandas()
    curr_df = table.scan().to_pandas()

    merged = base_df.merge(
        curr_df,
        on="invoice_id",
        suffixes=("_base", "_curr"),
        how="outer",
    )
    changed = merged[
        (merged["status_base"] != merged["status_curr"])
        | (merged["total_amount_base"] != merged["total_amount_curr"])
    ]
    print(f"Invoices changed vs '{baseline_tag}': {len(changed)}")
    if not changed.empty:
        cols = [
            "invoice_id",
            "status_base",
            "status_curr",
            "total_amount_base",
            "total_amount_curr",
        ]
        print(changed[cols].head(10).to_string(index=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync MongoDB ledger to Apache Iceberg.")
    parser.add_argument("--mongo-uri", default="mongodb://localhost:27017")
    parser.add_argument("--db-name", default="saas_revenue_audit")
    parser.add_argument("--namespace", default="revenue_audit")
    parser.add_argument("--warehouse", default="data/iceberg_warehouse")
    parser.add_argument("--tag", default=None, help="Optional snapshot tag e.g. month_end_close")
    parser.add_argument("--diff-tag", default=None, help="Compare current invoices against tag")
    args = parser.parse_args()

    warehouse_dir = Path(args.warehouse)
    sync_collections(
        mongo_uri=args.mongo_uri,
        db_name=args.db_name,
        namespace=args.namespace,
        warehouse_dir=warehouse_dir,
        tag_name=args.tag,
    )
    if args.diff_tag:
        diff_invoices_by_tag(warehouse_dir, args.namespace, args.diff_tag)


if __name__ == "__main__":
    main()