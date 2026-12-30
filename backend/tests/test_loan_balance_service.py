"""Tests for authoritative backend loan balance ledger & rate-revision calculations."""
from __future__ import annotations

import tempfile
import unittest
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.core.auth import create_access_token
from backend.app.main import create_app
from backend.app.services.loan_balance_service import (
    compute_authoritative_loan_progress,
    merge_payment_records,
)
from backend.app.tools import csv_data_loader, loan_data_tool
from backend.app.workflows.loan_workflow import LoanWorkflowRunner
from backend.app.workflows.persistence import WorkflowStore


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class LoanBalanceServiceTests(unittest.TestCase):
    def _base_loan(self, principal="100000.00", rate="10.00", term=12):
        emi = loan_data_tool.calculate_emi(principal, rate, term)
        return {
            "loan_id": "LOAN-T1",
            "customer_id": "CUST-T1",
            "principal": float(principal),
            "annual_rate": float(rate),
            "term_months": term,
            "calculated_emi": emi,
            "original_due_date": "2026-12-25",
        }

    def test_1_normal_emi_matches_independent_decimal_math(self):
        loan = self._base_loan()
        payments = [
            {"payment_id": f"P{i}", "loan_id": "LOAN-T1", "period_number": i, "due_date": f"2026-0{8+i}-15", "paid_date": f"2026-0{8+i}-14", "amount_paid": 8791.59, "status": "confirmed"}
            for i in range(1, 4)
        ]
        res = compute_authoritative_loan_progress(loan, payments)
        bal = Decimal("100000.00")
        r = Decimal("10.00") / Decimal("100") / Decimal("12")
        for i in range(1, 4):
            interest = _q2(bal * r)
            bal = _q2(bal + interest - Decimal("8791.59"))
            self.assertEqual(res["payment_history"][i - 1]["interest_charged"], float(interest))
            self.assertEqual(res["payment_history"][i - 1]["balance_after"], float(bal))
        self.assertEqual(res["current_balance"], 75925.71)
        self.assertEqual(res["paid_instalments"], 3)
        self.assertEqual(res["balance_status"], "verified")

    def test_2_higher_than_emi_reduces_balance_faster(self):
        loan = self._base_loan()
        res = compute_authoritative_loan_progress(
            loan,
            [{"payment_id": "P1", "loan_id": "LOAN-T1", "period_number": 1, "due_date": "2026-09-15", "paid_date": "2026-09-14", "amount_paid": 20000.00, "status": "paid"}],
        )
        # Opening 100000 + interest 833.33 - payment 20000 = 80833.33
        self.assertEqual(res["payment_history"][0]["interest_charged"], 833.33)
        self.assertEqual(res["payment_history"][0]["principal_repaid"], 19166.67)
        self.assertEqual(res["current_balance"], 80833.33)

    def test_3_lower_than_emi_and_negative_amortization(self):
        loan = self._base_loan()
        # Payment 500 < interest 833.33 -> unpaid interest capitalizes (+333.33)
        res = compute_authoritative_loan_progress(
            loan,
            [{"payment_id": "P1", "loan_id": "LOAN-T1", "period_number": 1, "due_date": "2026-09-15", "paid_date": "2026-09-14", "amount_paid": 500.00, "status": "paid"}],
        )
        self.assertEqual(res["payment_history"][0]["interest_charged"], 833.33)
        self.assertEqual(res["payment_history"][0]["principal_repaid"], -333.33)
        self.assertEqual(res["current_balance"], 100333.33)

    def test_4_rate_revision_applies_from_effective_date_only(self):
        loan = self._base_loan()
        payments = [
            {"payment_id": "P1", "loan_id": "LOAN-T1", "period_number": 1, "due_date": "2026-09-15", "paid_date": "2026-09-14", "amount_paid": 8791.59, "status": "paid"},
            {"payment_id": "P2", "loan_id": "LOAN-T1", "period_number": 2, "due_date": "2026-10-15", "paid_date": "2026-10-14", "amount_paid": 9120.00, "status": "paid", "payment_change_reason": "Interest rate revision during loan term"},
        ]
        revisions = [
            {"revision_id": "R1", "loan_id": "LOAN-T1", "effective_date": "2026-10-01", "annual_rate": 12.00, "reason": "Verified rate reset"},
        ]
        res = compute_authoritative_loan_progress(loan, payments, rate_revisions=revisions)
        # Period 1 untouched at 10.00%
        self.assertEqual(res["payment_history"][0]["applicable_annual_rate"], 10.0)
        self.assertEqual(res["payment_history"][0]["balance_after"], 92041.74)
        # Period 2 uses 12.00% (1% monthly on 92041.74 = 920.42)
        self.assertEqual(res["payment_history"][1]["applicable_annual_rate"], 12.0)
        self.assertEqual(res["payment_history"][1]["interest_charged"], 920.42)
        self.assertEqual(res["payment_history"][1]["balance_after"], 83842.16)
        self.assertEqual(res["balance_status"], "verified")
        self.assertEqual(res["applicable_annual_rate"], 12.0)

    def test_5_missed_period_continues_accruing_interest(self):
        loan = self._base_loan()
        payments = [
            {"payment_id": "P1", "loan_id": "LOAN-T1", "period_number": 1, "due_date": "2026-09-15", "paid_date": "2026-09-14", "amount_paid": 8791.59, "status": "paid"},
            {"payment_id": "P3", "loan_id": "LOAN-T1", "period_number": 3, "due_date": "2026-11-15", "paid_date": "2026-11-14", "amount_paid": 8791.59, "status": "paid"},
        ]
        res = compute_authoritative_loan_progress(loan, payments)
        self.assertEqual(res["paid_instalments"], 2)
        missed = res["payment_history"][1]
        self.assertEqual(missed["period_number"], 2)
        self.assertEqual(missed["status"], "missed")
        # Period 2 interest accrued on 92041.74 = 767.01 -> closing = 92808.75
        self.assertEqual(missed["interest_charged"], 767.01)
        self.assertEqual(missed["balance_after"], 92808.75)

    def test_6_pending_failed_and_reversed_payments_excluded(self):
        loan = self._base_loan()
        payments = [
            {"payment_id": "P1", "loan_id": "LOAN-T1", "period_number": 1, "due_date": "2026-09-15", "paid_date": "2026-09-14", "amount_paid": 8791.59, "status": "paid"},
            {"payment_id": "P2", "loan_id": "LOAN-T1", "period_number": 2, "due_date": "2026-10-15", "paid_date": None, "amount_paid": 8791.59, "status": "pending"},
            {"payment_id": "P3", "loan_id": "LOAN-T1", "period_number": 3, "due_date": "2026-11-15", "paid_date": None, "amount_paid": 8791.59, "status": "failed"},
            {"payment_id": "P4", "loan_id": "LOAN-T1", "period_number": 4, "due_date": "2026-12-15", "paid_date": "2026-12-14", "amount_paid": 8791.59, "status": "reversed"},
        ]
        res = compute_authoritative_loan_progress(loan, payments)
        self.assertEqual(res["paid_instalments"], 1)
        statuses = [r["status"] for r in res["payment_history"] if r["payment_id"] in ("P2", "P3", "P4")]
        self.assertEqual(statuses, ["pending", "failed", "reversed"])
        self.assertTrue(all(r["balance_after"] is None for r in res["payment_history"] if r["payment_id"] in ("P2", "P3", "P4")))

    def test_7_and_8_sqlite_idempotency_and_reversal_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = WorkflowStore(Path(tmp) / "ledger.db")
            row1, created1 = store.record_loan_payment(
                {
                    "payment_id": "PAY-DUP-1",
                    "loan_id": "LOAN-T1",
                    "customer_id": "CUST-T1",
                    "period_number": 1,
                    "due_date": "2026-09-15",
                    "paid_date": "2026-09-14",
                    "scheduled_emi": 8791.59,
                    "amount_paid": 8791.59,
                    "status": "confirmed",
                }
            )
            row2, created2 = store.record_loan_payment(
                {
                    "payment_id": "PAY-DUP-1",
                    "loan_id": "LOAN-T1",
                    "customer_id": "CUST-T1",
                    "period_number": 1,
                    "amount_paid": 8791.59,
                }
            )
            self.assertTrue(created1)
            self.assertFalse(created2)
            self.assertEqual(row1["payment_id"], row2["payment_id"])

            # Reversal overrides CSV row with same payment_id
            store.update_loan_payment_status("PAY-DUP-1", "reversed")
            merged = merge_payment_records(
                [{"payment_id": "PAY-DUP-1", "loan_id": "LOAN-T1", "period_number": 1, "due_date": "2026-09-15", "paid_date": "2026-09-14", "amount_paid": 8791.59}],
                store.list_loan_payments(loan_id="LOAN-T1", customer_id="CUST-T1"),
            )
            self.assertEqual(len(merged), 1)
            self.assertEqual(merged[0]["status"], "reversed")

    def test_9_fully_paid_loan_stops_projection(self):
        loan = self._base_loan()
        res = compute_authoritative_loan_progress(
            loan,
            [{"payment_id": "P1", "loan_id": "LOAN-T1", "period_number": 1, "due_date": "2026-09-15", "paid_date": "2026-09-14", "amount_paid": 100833.33, "status": "paid"}],
        )
        self.assertTrue(res["is_paid_off"])
        self.assertEqual(res["balance_status"], "paid_off")
        self.assertEqual(res["current_balance"], 0.0)
        self.assertEqual(res["projected_balance_points"], [])

    def test_real_loan001_incomplete_rate_history_and_loan002_verified_and_ownership(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "api.db"
            runner = LoanWorkflowRunner(db_path=db_path)
            app = create_app()
            from backend.app.api.routes import get_workflow_runner

            app.dependency_overrides[get_workflow_runner] = lambda: runner
            c1_tok = create_access_token(actor_id="cust-u1", role="customer", customer_id="CUST-001")
            headers = {"Authorization": f"Bearer {c1_tok}"}
            with TestClient(app) as client:
                r = client.get("/api/v1/customers/CUST-001/overview", headers=headers)
                self.assertEqual(r.status_code, 200)
                data = r.json()
                l1 = data["loan_progress_by_id"]["LOAN-001"]
                l2 = data["loan_progress_by_id"]["LOAN-002"]

                # LOAN-001: periods 1-3 verified; period 4 refuses to invent revised rate!
                self.assertEqual(l1["balance_status"], "incomplete_rate_history")
                self.assertIsNone(l1["current_balance"])
                self.assertEqual(l1["last_verified_period"], 3)
                self.assertEqual(l1["last_verified_balance"], 75925.71)
                self.assertEqual(len(l1["recorded_balance_points"]), 4)  # periods 0, 1, 2, 3 ONLY
                self.assertEqual(l1["projected_balance_points"], [])
                self.assertEqual(l1["payment_history"][3]["balance_status"], "missing_rate_revision")
                self.assertIsNone(l1["payment_history"][3]["balance_after"])
                self.assertTrue(l1["missing_data"])

                # LOAN-002: fully verified through period 4
                self.assertEqual(l2["balance_status"], "verified")
                self.assertEqual(l2["current_balance"], 1174566.67)
                self.assertEqual(l2["paid_instalments"], 4)
                self.assertEqual(len(l2["recorded_balance_points"]), 5)  # 0..4
                self.assertTrue(len(l2["projected_balance_points"]) > 100)
                # Backward-compatible payment_history fields preserved for Loans & Payments UI
                first_pay = data["payment_history"][0]
                self.assertEqual(first_pay["emi_amount"], 8791.59)
                self.assertIs(first_pay["on_time"], True)
                fourth_pay = data["payment_history"][3]
                self.assertEqual(fourth_pay["emi_amount"], 9120.0)
                self.assertIs(fourth_pay["on_time"], True)

                # Test 10: customer ownership isolation
                denied = client.get("/api/v1/customers/CUST-002/overview", headers=headers)
                self.assertEqual(denied.status_code, 403)
