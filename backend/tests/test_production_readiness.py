from __future__ import annotations

import base64
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.core.auth import (
    _b64url_encode,
    api_rate_limiter,
    create_access_token,
    get_client_ip,
    login_rate_limiter,
)
from backend.app.core.auth_service import ensure_demo_users, hash_password
from backend.app.core.config import get_settings, validate_production_secret
from backend.app.core.llm_client import validate_narrative_summary
from backend.app.main import create_app
from backend.app.services.document_storage import sanitize_original_filename
from backend.app.workflows.loan_workflow import LoanWorkflowRunner
from backend.app.workflows.persistence import apply_migrations
from backend.scripts.backup_db import backup_sqlite_db


SAMPLE_PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"
SAMPLE_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"


class ProductionReadinessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "prod_ready.db"
        self.upload_dir = Path(self.tmp_dir.name) / "uploads"
        self.env_patch = patch.dict(
            os.environ,
            {
                "APP_ENV": "development",
                "AUTH_SECRET_KEY": "test-production-readiness-secret-key-xyz",
                "DOCUMENT_STORAGE_DIR": str(self.upload_dir),
                "DEMO_CUSTOMER_PASSWORD": "TestCustPassword!1",
                "DEMO_EMPLOYEE_PASSWORD": "TestEmpPassword!1",
            },
        )
        self.env_patch.start()
        login_rate_limiter._buckets.clear()
        api_rate_limiter._buckets.clear()

        self.app = create_app()
        self.app.state.workflow_runner = LoanWorkflowRunner(db_path=self.db_path)
        ensure_demo_users(self.app.state.workflow_runner.store)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.env_patch.stop()
        self.tmp_dir.cleanup()

    @staticmethod
    def _auth(token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}

    def _login(self, username: str, password: str) -> dict:
        r = self.client.post("/api/v1/auth/login", json={"username": username, "password": password})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_schema_migration_version_and_backup_script(self) -> None:
        store = self.app.state.workflow_runner.store
        self.assertEqual(store.get_schema_version(), 3)

        backup_dir = Path(self.tmp_dir.name) / "backups"
        out = backup_sqlite_db(self.db_path, backup_dir)
        self.assertTrue(out.exists())
        conn = sqlite3.connect(str(out))
        try:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
        finally:
            conn.close()

    def test_bcrypt_login_refresh_rotation_logout_and_lockout(self) -> None:
        # Password stored as bcrypt hash, never plaintext
        user_row = self.app.state.workflow_runner.store.get_user_by_username("cust001")
        self.assertIsNotNone(user_row)
        self.assertTrue(user_row["password_hash"].startswith("$2"))
        self.assertNotIn("TestCustPassword!1", user_row["password_hash"])

        # Login returns access + refresh tokens and Cache-Control: no-store
        r_login = self.client.post(
            "/api/v1/auth/login",
            json={"username": "cust001", "password": "TestCustPassword!1"},
        )
        self.assertEqual(r_login.status_code, 200)
        self.assertEqual(r_login.headers.get("cache-control"), "no-store")
        session = r_login.json()
        access_tok = session["access_token"]
        refresh_tok = session["refresh_token"]
        self.assertEqual(session["user"]["customer_id"], "CUST-001")

        # /auth/me works
        r_me = self.client.get("/api/v1/auth/me", headers=self._auth(access_tok))
        self.assertEqual(r_me.status_code, 200)
        self.assertEqual(r_me.json()["username"], "cust001")

        # Refresh rotates single-use token
        r_ref = self.client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_tok})
        self.assertEqual(r_ref.status_code, 200)
        new_access = r_ref.json()["access_token"]
        new_refresh = r_ref.json()["refresh_token"]
        self.assertNotEqual(new_refresh, refresh_tok)

        # Reusing old refresh token MUST fail (401)
        r_reuse = self.client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_tok})
        self.assertEqual(r_reuse.status_code, 401)

        # Logout revokes active access token JTI & refresh token immediately
        r_out = self.client.post(
            "/api/v1/auth/logout",
            headers=self._auth(new_access),
            json={"refresh_token": new_refresh},
        )
        self.assertEqual(r_out.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=self._auth(new_access)).status_code, 401)
        self.assertEqual(
            self.client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh}).status_code,
            401,
        )

        # Account lockout after 5 wrong passwords on cust002
        for _ in range(5):
            r_fail = self.client.post(
                "/api/v1/auth/login",
                json={"username": "cust002", "password": "wrong-password"},
            )
            self.assertEqual(r_fail.status_code, 401)
        r_locked = self.client.post(
            "/api/v1/auth/login",
            json={"username": "cust002", "password": "TestCustPassword!1"},
        )
        self.assertEqual(r_locked.status_code, 423)

        # Rate limiter blocks excessive bursts (max 10 per window)
        login_rate_limiter._buckets.clear()
        with patch.dict(os.environ, {"LOGIN_RATE_LIMIT_MAX_ATTEMPTS": "2"}):
            self.client.post("/api/v1/auth/login", json={"username": "ghost", "password": "bad"})
            self.client.post("/api/v1/auth/login", json={"username": "ghost", "password": "bad"})
            r_429 = self.client.post("/api/v1/auth/login", json={"username": "ghost", "password": "bad"})
            self.assertEqual(r_429.status_code, 429)

    def test_jwt_header_alg_and_production_secret_validation(self) -> None:
        # Forged alg=none header signed with HMAC must still be rejected
        bad_header = _b64url_encode(json.dumps({"alg": "none", "typ": "JWT"}).encode("utf-8"))
        payload = _b64url_encode(
            json.dumps(
                {
                    "sub": "attacker",
                    "role": "relationship_manager",
                    "exp": int(time.time()) + 3600,
                    "env": "development",
                }
            ).encode("utf-8")
        )
        import hashlib, hmac

        sig = _b64url_encode(
            hmac.new(
                os.environ["AUTH_SECRET_KEY"].encode("utf-8"),
                f"{bad_header}.{payload}".encode("ascii"),
                hashlib.sha256,
            ).digest()
        )
        r_alg = self.client.get("/api/v1/requests", headers=self._auth(f"{bad_header}.{payload}.{sig}"))
        self.assertEqual(r_alg.status_code, 401)

        # Production rejects placeholder, empty, short, low-diversity, and low-entropy secrets
        # and never leaks the secret value in error messages.
        weak_samples = [
            "",
            "replace-with-strong-random-development-secret",
            "short-secret-123",
            "a" * 48,
            "abababababababababababababababababababab",
            "01234567012345670123456701234567",
        ]
        for bad in weak_samples:
            with self.assertRaises(ValueError) as ctx:
                validate_production_secret(bad, exc_type=ValueError)
            if bad:
                self.assertNotIn(bad, str(ctx.exception))

        # Valid high-entropy production secret passes
        import secrets

        strong_secret = secrets.token_urlsafe(32)
        self.assertEqual(validate_production_secret(strong_secret), strong_secret)

        # Production hides workflow_db path in /health and /ready
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "production",
                "AUTH_SECRET_KEY": strong_secret,
            },
        ):
            rh = self.client.get("/api/v1/health")
            self.assertEqual(rh.status_code, 200)
            self.assertNotIn("workflow_db", rh.json())

    def test_secure_document_upload_download_isolation_and_verification(self) -> None:
        cust1 = self._login("cust001", "TestCustPassword!1")["access_token"]
        cust2 = self._login("cust002", "TestCustPassword!1")["access_token"]
        lsa = self._login("lsa01", "TestEmpPassword!1")["access_token"]

        # Filename sanitization strips traversal
        self.assertEqual(sanitize_original_filename("../../secret/id card.pdf"), "id_card.pdf")

        # Create a request for CUST-001
        r_req = self.client.post(
            "/api/v1/requests",
            headers=self._auth(cust1),
            json={"customer_id": "CUST-001", "request_type": "documents_needed"},
        )
        self.assertEqual(r_req.status_code, 201)
        req_id = r_req.json()["request_id"]

        # Fake PDF (HTML bytes renamed to .pdf) rejected by magic-byte check
        r_fake = self.client.post(
            "/api/v1/documents/upload",
            headers=self._auth(cust1),
            json={
                "customer_id": "CUST-001",
                "request_id": req_id,
                "document_category": "Address proof",
                "filename": "fake.pdf",
                "content_type": "application/pdf",
                "content_base64": base64.b64encode(b"<script>alert(1)</script>").decode("ascii"),
            },
        )
        self.assertEqual(r_fake.status_code, 400)

        # Disallowed extension rejected
        r_ext = self.client.post(
            "/api/v1/documents/upload",
            headers=self._auth(cust1),
            json={
                "customer_id": "CUST-001",
                "document_category": "Address proof",
                "filename": "payload.exe",
                "content_base64": base64.b64encode(b"MZ12345").decode("ascii"),
            },
        )
        self.assertEqual(r_ext.status_code, 400)

        # Valid PDF upload starts as 'pending' — NEVER auto-verified!
        r_up = self.client.post(
            "/api/v1/documents/upload",
            headers=self._auth(cust1),
            json={
                "customer_id": "CUST-001",
                "loan_id": "LOAN-001",
                "request_id": req_id,
                "document_category": "Address proof",
                "filename": "../utility_bill.pdf",
                "content_type": "application/pdf",
                "content_base64": base64.b64encode(SAMPLE_PDF).decode("ascii"),
            },
        )
        self.assertEqual(r_up.status_code, 201, r_up.text)
        doc = r_up.json()
        doc_id = doc["document_id"]
        self.assertEqual(doc["verification_status"], "pending")
        self.assertEqual(doc["original_filename"], "utility_bill.pdf")
        self.assertNotIn("storage_key", doc)

        # Customer 2 cannot view or download Customer 1's document
        self.assertEqual(
            self.client.get(f"/api/v1/documents/{doc_id}", headers=self._auth(cust2)).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/documents/{doc_id}/download", headers=self._auth(cust2)).status_code,
            403,
        )
        # Customer cannot self-verify
        self.assertEqual(
            self.client.post(
                f"/api/v1/documents/{doc_id}/verify",
                headers=self._auth(cust1),
                json={"status": "verified", "notes": "self approve"},
            ).status_code,
            403,
        )

        # Employee download returns attachment headers and exact bytes
        r_dl = self.client.get(f"/api/v1/documents/{doc_id}/download", headers=self._auth(lsa))
        self.assertEqual(r_dl.status_code, 200)
        self.assertEqual(r_dl.content, SAMPLE_PDF)
        self.assertEqual(r_dl.headers.get("x-content-type-options"), "nosniff")
        self.assertIn("attachment;", r_dl.headers.get("content-disposition", ""))

        # Reject without notes fails (400)
        self.assertEqual(
            self.client.post(
                f"/api/v1/documents/{doc_id}/verify",
                headers=self._auth(lsa),
                json={"status": "rejected", "notes": "  "},
            ).status_code,
            400,
        )

        # LSA verifies document -> persisted + audit event appended
        r_ver = self.client.post(
            f"/api/v1/documents/{doc_id}/verify",
            headers=self._auth(lsa),
            json={"status": "verified", "notes": "Address matches customer profile"},
        )
        self.assertEqual(r_ver.status_code, 200)
        self.assertEqual(r_ver.json()["verification_status"], "verified")
        audit_types = [e["event_type"] for e in self.app.state.workflow_runner.store.get_audit_events(req_id)]
        self.assertIn("document_uploaded", audit_types)
        self.assertIn("document_verified", audit_types)

    def test_security_headers_redaction_escalation_and_pagination(self) -> None:
        cust1 = self._login("cust001", "TestCustPassword!1")["access_token"]
        lsa = self._login("lsa01", "TestEmpPassword!1")["access_token"]
        rm = self._login("rm01", "TestEmpPassword!1")["access_token"]

        for rt in ("payment_change", "loan_modification"):
            r = self.client.post(
                "/api/v1/requests",
                headers=self._auth(cust1),
                json={"customer_id": "CUST-001", "request_type": rt, "context": {"loan_id": "LOAN-001"}},
            )
            self.assertEqual(r.status_code, 201)
            self.assertEqual(r.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(r.headers.get("x-frame-options"), "DENY")
            self.assertTrue(r.headers.get("x-request-id"))

        # Pagination works with X-Total-Count
        r_page = self.client.get("/api/v1/requests?limit=1&offset=0", headers=self._auth(lsa))
        self.assertEqual(r_page.status_code, 200)
        self.assertEqual(len(r_page.json()), 1)
        self.assertEqual(r_page.headers.get("x-total-count"), "2")

        req_id = r_page.json()[0]["request_id"]
        # LSA completes review with internal note
        self.assertEqual(
            self.client.post(
                f"/api/v1/requests/{req_id}/review",
                headers=self._auth(lsa),
                json={"action": "complete_review", "notes": "INTERNAL-ONLY-LSA-NOTE"},
            ).status_code,
            200,
        )

        # Customer MUST NOT see internal lsa_review notes or actor IDs
        r_cust_view = self.client.get(f"/api/v1/requests/{req_id}", headers=self._auth(cust1))
        self.assertEqual(r_cust_view.status_code, 200)
        self.assertIsNone(r_cust_view.json().get("lsa_review"))
        self.assertIsNone(r_cust_view.json().get("decided_by"))

        # Employee DOES see lsa_review details
        r_emp_view = self.client.get(f"/api/v1/requests/{req_id}", headers=self._auth(rm))
        self.assertEqual(r_emp_view.status_code, 200)
        self.assertEqual(r_emp_view.json()["lsa_review"]["notes"], "INTERNAL-ONLY-LSA-NOTE")

        # RM escalation MUST keep decision=None (not a final decision!)
        r_esc = self.client.post(
            f"/api/v1/requests/{req_id}/decision",
            headers=self._auth(rm),
            json={"decision": "escalate", "feedback": "Senior review requested"},
        )
        self.assertEqual(r_esc.status_code, 200)
        self.assertTrue(r_esc.json()["escalation_required"])
        self.assertIsNone(r_esc.json()["decision"])

        # Final RM approval exposes decided_by & decided_at to employees, redacts decided_by from customer
        r_app = self.client.post(
            f"/api/v1/requests/{req_id}/decision",
            headers=self._auth(rm),
            json={"decision": "approve", "feedback": "Approved after senior review"},
        )
        self.assertEqual(r_app.status_code, 200)
        self.assertEqual(r_app.json()["decided_by"], "rm-manager-1")
        self.assertIsNotNone(r_app.json()["decided_at"])
        r_cust_final = self.client.get(f"/api/v1/requests/{req_id}", headers=self._auth(cust1))
        self.assertIsNone(r_cust_final.json().get("decided_by"))
        self.assertEqual(r_cust_final.json()["decision"], "approved")

    def test_llm_guardrail_rejects_decision_claims(self) -> None:
        self.assertIsNone(validate_narrative_summary("Your request is approved immediately."))
        self.assertIsNone(validate_narrative_summary("Final decision: rejected due to DTI."))
        safe = validate_narrative_summary("All policy conditions appear met pending employee review.")
        self.assertEqual(safe, "All policy conditions appear met pending employee review.")

    def test_workflow_does_not_reinvoke_policy_rag_inside_eligibility(self) -> None:
        from backend.app.agents import eligibility_document_agent

        with patch.object(eligibility_document_agent, "policy_retrieve_policy") as mock_rag:
            runner = LoanWorkflowRunner(db_path=self.db_path)
            rec, _ = runner.start_request(
                customer_id="CUST-001",
                request_type="loan_modification",
                context={"loan_id": "LOAN-001"},
            )
            self.assertEqual(rec["status"], "awaiting_approval")
            mock_rag.assert_not_called()

    def test_workflow_runs_account_investigation_once_for_existing_and_missing_customer(self) -> None:
        from backend.app.agents import account_investigator, eligibility_document_agent

        real_investigate = account_investigator.investigate_request
        for cust_id, ctx in (
            ("CUST-001", {"loan_id": "LOAN-001"}),
            ("CUST-DOES-NOT-EXIST-999", None),
        ):
            calls = []

            def spy_investigate(*args, **kwargs):
                calls.append((args, kwargs))
                return real_investigate(*args, **kwargs)

            with patch.object(eligibility_document_agent, "investigate_request", side_effect=spy_investigate):
                runner = LoanWorkflowRunner(db_path=self.db_path, investigate_fn=spy_investigate)
                rec, _ = runner.start_request(
                    customer_id=cust_id,
                    request_type="loan_modification",
                    context=ctx,
                )
                self.assertEqual(len(calls), 1, f"Expected exactly 1 investigation for {cust_id}, got {len(calls)}")
                snap = runner.get_checkpoint_snapshot(rec["request_id"])
                self.assertTrue(snap["values"].get("investigation_completed"))
                self.assertIn("account_investigation", snap["values"].get("completed_stages") or [])

    def test_sqlite_migration_safety_on_disposable_copy_and_rollback(self) -> None:
        import shutil

        root_dir = Path(__file__).resolve().parents[2]
        pre_v2_backup = root_dir / "backend" / "data" / "backups" / "loan_servicing_backup_20261226_104002.db"
        source_db = pre_v2_backup if pre_v2_backup.exists() else (root_dir / "backend" / "data" / "workflow" / "loan_servicing.db")
        if not source_db.exists():
            self.skipTest("Source SQLite DB not present")

        copy_db = Path(self.tmp_dir.name) / "disposable_copy.db"
        shutil.copy2(source_db, copy_db)

        conn_before = sqlite3.connect(str(copy_db))
        try:
            counts_before = {
                t: conn_before.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("requests", "audit_events", "clarifications", "notifications", "idempotency_keys")
            }
            has_mig_table = (
                conn_before.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
                ).fetchone()
                is not None
            )
            already_v2 = has_mig_table and (
                {r[0] for r in conn_before.execute("SELECT version FROM schema_migrations").fetchall()} >= {1, 2}
            )
        finally:
            conn_before.close()

        # First migration on disposable copy: upgrades pre-v2 DB with backup, or no-ops idempotently if already v2
        res1 = apply_migrations(copy_db)
        if already_v2:
            self.assertEqual(res1["applied"], [])
        else:
            self.assertEqual(res1["applied"], [1, 2, 3])
            self.assertIsNotNone(res1["backup_path"])
            self.assertTrue(Path(res1["backup_path"]).exists())

        conn_after = sqlite3.connect(str(copy_db))
        try:
            self.assertEqual(conn_after.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            for t, cnt in counts_before.items():
                self.assertEqual(conn_after.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0], cnt)
            versions = [r[0] for r in conn_after.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
            self.assertEqual(versions, [1, 2, 3])
        finally:
            conn_after.close()

        # Second run is strictly idempotent (no new migrations, no redundant backup)
        res2 = apply_migrations(copy_db)
        self.assertEqual(res2["applied"], [])
        self.assertIsNone(res2["backup_path"])

        # Failing v4 migration rolls back atomically leaving v3 intact
        bad_migrations = [
            (4, "004_broken_migration", "CREATE TABLE temp_should_rollback (id INT); SELECT * FROM nonexistent_table;")
        ]
        with self.assertRaises(sqlite3.OperationalError):
            apply_migrations(copy_db, migrations=bad_migrations, backup_before_migrate=False)

        conn_rb = sqlite3.connect(str(copy_db))
        try:
            tbl = conn_rb.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='temp_should_rollback'"
            ).fetchone()
            self.assertIsNone(tbl)
            versions_rb = [r[0] for r in conn_rb.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
            self.assertEqual(versions_rb, [1, 2, 3])
        finally:
            conn_rb.close()

    def test_chromadb_metadata_reindex_on_disposable_copy(self) -> None:
        import shutil
        from backend.app.rag import vector_store

        live_chroma = Path(__file__).resolve().parents[2] / "chroma_db"
        if not live_chroma.exists():
            self.skipTest("Live chroma_db not present")

        copy_chroma = Path(self.tmp_dir.name) / "chroma_copy"
        shutil.copytree(live_chroma, copy_chroma)
        try:
            # Re-index twice on disposable copy -> zero duplicates & full metadata
            vector_store.index_policy_documents(doc_version="demo-v1", db_path=copy_chroma)
            vector_store.index_policy_documents(doc_version="demo-v1", db_path=copy_chroma)

            col = vector_store._get_collection(db_path=copy_chroma)
            data = col.get(include=["metadatas"])
            self.assertEqual(len(data["ids"]), 7)
            for meta in data["metadatas"]:
                for required_key in (
                    "filename",
                    "page",
                    "chunk_index",
                    "doc_version",
                    "content_hash",
                    "is_fictional_demo",
                    "source_type",
                ):
                    self.assertIn(required_key, meta)
                self.assertEqual(meta["doc_version"], "demo-v1")
                self.assertIs(meta["is_fictional_demo"], True)
                self.assertEqual(meta["source_type"], "fictional_demo_policy")

            # Verify retrieval citations remain intact
            sr = vector_store.search_policies("deferral conditions", db_path=copy_chroma)
            self.assertFalse(sr["no_evidence"])
            self.assertEqual(sr["results"][0]["filename"], "deferral_policy.pdf")
            self.assertEqual(sr["results"][0]["page"], 1)
        finally:
            import gc

            vector_store.release_cached_client(copy_chroma)
            gc.collect()

    def test_api_rate_limiting_and_trusted_proxy_client_ip(self) -> None:
        from types import SimpleNamespace

        # Untrusted peer cannot spoof X-Forwarded-For
        fake_req_untrusted = SimpleNamespace(
            client=SimpleNamespace(host="198.51.100.5"),
            headers={"X-Forwarded-For": "203.0.113.9"},
        )
        self.assertEqual(get_client_ip(fake_req_untrusted, trusted_proxies={"10.0.0.1"}), "198.51.100.5")

        # Trusted proxy uses rightmost untrusted hop from X-Forwarded-For
        fake_req_trusted = SimpleNamespace(
            client=SimpleNamespace(host="10.0.0.1"),
            headers={"X-Forwarded-For": "203.0.113.9, 10.0.0.2"},
        )
        self.assertEqual(get_client_ip(fake_req_trusted, trusted_proxies={"10.0.0.1", "10.0.0.2"}), "203.0.113.9")

        # API_RATE_LIMIT_PER_MINUTE enforces 429 on API routes while leaving /health and /ready unthrottled
        api_rate_limiter._buckets.clear()
        with patch.dict(os.environ, {"API_RATE_LIMIT_PER_MINUTE": "10"}):
            for _ in range(10):
                r = self.client.get("/api/v1/requests")
                self.assertEqual(r.status_code, 401)
            r_429 = self.client.get("/api/v1/requests")
            self.assertEqual(r_429.status_code, 429)
            self.assertEqual(r_429.headers.get("retry-after"), "60")
            self.assertEqual(self.client.get("/api/v1/health").status_code, 200)
            self.assertEqual(self.client.get("/api/v1/ready").status_code, 200)

        # Login IP burst limit throttles username spraying from one IP
        login_rate_limiter._buckets.clear()
        with patch.dict(
            os.environ,
            {
                "API_RATE_LIMIT_PER_MINUTE": "300",
                "LOGIN_RATE_LIMIT_MAX_ATTEMPTS": "10",
                "LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS": "2",
            },
        ):
            self.client.post("/api/v1/auth/login", json={"username": "spray1", "password": "bad"})
            self.client.post("/api/v1/auth/login", json={"username": "spray2", "password": "bad"})
            r_spray = self.client.post("/api/v1/auth/login", json={"username": "spray3", "password": "bad"})
            self.assertEqual(r_spray.status_code, 429)
