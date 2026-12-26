"""Automated verification tests for the SaaS revenue audit pipeline."""

from __future__ import annotations

import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
REPORT_PATH = ROOT / "audit_report.json"
MANIFEST_PATH = ROOT / "audit_manifest.json"


@pytest.fixture(scope="module")
def audit_report() -> dict:
    assert REPORT_PATH.exists(), f"Missing {REPORT_PATH}. Run audits/run_revenue_checks.py first."
    return json.loads(REPORT_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def audit_manifest() -> dict:
    assert MANIFEST_PATH.exists(), f"Missing {MANIFEST_PATH}. Run scripts/seed_mongo_saas.py first."
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def test_table_counts_match_manifest(audit_report: dict, audit_manifest: dict) -> None:
    assert audit_report["table_counts"] == audit_manifest["counts"]


@pytest.mark.parametrize(
    "anomaly_key",
    [
        "zombie_trials",
        "proration_misses",
        "uncollected_renewals",
        "asc606_cutoff_errors",
        "post_close_edits",
    ],
)
def test_anomaly_reconciles_with_manifest(audit_report: dict, anomaly_key: str) -> None:
    reconciliation = audit_report["manifest_reconciliation"]
    assert anomaly_key in reconciliation, f"{anomaly_key} missing from reconciliation"
    entry = reconciliation[anomaly_key]
    assert entry["match"] is True, f"{anomaly_key} mismatch: {entry}"
    assert entry["actual"] == entry["expected"]


def test_quantified_dollar_exposure_is_positive(audit_report: dict) -> None:
    findings = audit_report["findings"]
    assert findings["proration_misses"]["amount"] > 0
    assert findings["uncollected_renewals"]["amount"] > 0
    assert findings["asc606_cutoff_errors"]["amount"] > 0