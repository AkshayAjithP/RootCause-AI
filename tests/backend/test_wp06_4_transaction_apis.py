"""PostgreSQL API integration tests for M03 WP-06.4 Transaction, Resolution & Linking APIs."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.rate_limit import rate_limiter  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import (  # noqa: E402
    DocumentLinkMethod,
    DocumentLinkStatus,
    DocumentLinkType,
    FinancialDocumentType,
    ImportBatch,
    ImportBatchStatus,
    ImportFile,
    ImportRecord,
    ImportRecordStatus,
    SecurityAuditLog,
    StorageProvider,
    User,
    Vendor,
    Workspace,
    WorkspaceMembership,
    WorkspaceRole,
)

_ALLOWED_SCHEMES = {"postgresql", "postgresql+psycopg"}
_ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ALLOWED_DATABASES = {"rootcause_wp06_test", "rootcause_test"}


def _require_isolated_test_db_url() -> str:
    raw = os.environ.get("DATABASE_URL", "").strip()
    if not raw:
        pytest.skip("DATABASE_URL is not set; skipping PostgreSQL integration test.")
    try:
        parsed = make_url(raw)
    except ArgumentError:
        pytest.fail("Refusing to run tests with malformed DATABASE_URL.")
    if parsed.drivername not in _ALLOWED_SCHEMES:
        pytest.fail(f"Unsupported scheme '{parsed.drivername}'.")
    if (parsed.host or "").lower() not in _ALLOWED_HOSTS:
        pytest.fail("Refusing to run destructive tests on non-local host.")
    if (parsed.database or "") not in _ALLOWED_DATABASES:
        pytest.fail("Refusing to run destructive tests on unapproved database.")
    return raw


@pytest.fixture(scope="module")
def pg_engine():
    db_url = _require_isolated_test_db_url()
    engine = create_engine(db_url)
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    yield engine
    engine.dispose()


@pytest.fixture()
def session_factory(pg_engine):
    return sessionmaker(bind=pg_engine, expire_on_commit=False)


@pytest.fixture()
def api_client(session_factory, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "wp064-test-jwt-secret-key-minimum-32-characters",
    )
    get_settings.cache_clear()
    rate_limiter.reset()
    app = create_app()

    def _override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _setup_workspace_users(db: Session, suffix: str) -> dict[str, Any]:
    uid = uuid.uuid4().hex[:6]
    pw_hash = hash_password("TestPass123!")

    admin = User(
        username=f"adm_{suffix}_{uid}",
        email=f"adm_{suffix}_{uid}@example.com",
        password_hash=pw_hash,
        full_name="Admin User",
        must_change_password=False,
    )
    analyst = User(
        username=f"ana_{suffix}_{uid}",
        email=f"ana_{suffix}_{uid}@example.com",
        password_hash=pw_hash,
        full_name="Analyst User",
        must_change_password=False,
    )
    reviewer = User(
        username=f"rev_{suffix}_{uid}",
        email=f"rev_{suffix}_{uid}@example.com",
        password_hash=pw_hash,
        full_name="Reviewer User",
        must_change_password=False,
    )
    super_admin = User(
        username=f"sa_{suffix}_{uid}",
        email=f"sa_{suffix}_{uid}@example.com",
        password_hash=pw_hash,
        full_name="Super Admin",
        is_super_admin=True,
        must_change_password=False,
    )
    db.add_all([admin, analyst, reviewer, super_admin])
    db.flush()

    ws = Workspace(
        name=f"WP06.4 WS {suffix} {uid}",
        slug=f"wp064-ws-{suffix}-{uid}",
        created_by_user_id=admin.id,
    )
    other_ws = Workspace(
        name=f"WP06.4 Other {suffix} {uid}",
        slug=f"wp064-other-{suffix}-{uid}",
        created_by_user_id=admin.id,
    )
    db.add_all([ws, other_ws])
    db.flush()

    db.add_all(
        [
            WorkspaceMembership(
                workspace_id=ws.id,
                user_id=admin.id,
                role=WorkspaceRole.WORKSPACE_ADMIN,
            ),
            WorkspaceMembership(
                workspace_id=ws.id,
                user_id=analyst.id,
                role=WorkspaceRole.ANALYST,
            ),
            WorkspaceMembership(
                workspace_id=ws.id,
                user_id=reviewer.id,
                role=WorkspaceRole.REVIEWER,
            ),
            WorkspaceMembership(
                workspace_id=other_ws.id,
                user_id=admin.id,
                role=WorkspaceRole.WORKSPACE_ADMIN,
            ),
        ]
    )
    db.commit()
    return {
        "admin": admin,
        "analyst": analyst,
        "reviewer": reviewer,
        "super_admin": super_admin,
        "ws": ws,
        "other_ws": other_ws,
    }


def _login_headers(
    client: TestClient, username: str, workspace_id: uuid.UUID
) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"identifier": username, "password": "TestPass123!"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {
        "Authorization": f"Bearer {token}",
        "X-Workspace-ID": str(workspace_id),
    }


def _seed_validated_batch(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    document_type: FinancialDocumentType,
    rows: list[dict[str, Any]],
) -> ImportBatch:
    batch = ImportBatch(
        workspace_id=workspace_id,
        uploaded_by_user_id=user_id,
        document_type=document_type,
        status=ImportBatchStatus.VALIDATED,
        total_rows=len(rows),
        valid_rows=len(rows),
    )
    db.add(batch)
    db.flush()
    imp_file = ImportFile(
        workspace_id=workspace_id,
        import_batch_id=batch.id,
        original_filename=f"{document_type.value}.csv",
        content_type="text/csv",
        file_size_bytes=128,
        file_hash=uuid.uuid4().hex * 2,
        storage_provider=StorageProvider.LOCAL,
        storage_key=f"private/secret/storage/{workspace_id}/{uuid.uuid4().hex}.csv",
    )
    db.add(imp_file)
    db.flush()
    for idx, payload in enumerate(rows, start=1):
        db.add(
            ImportRecord(
                workspace_id=workspace_id,
                import_batch_id=batch.id,
                import_file_id=imp_file.id,
                row_number=idx,
                row_hash=uuid.uuid4().hex * 2,
                raw_payload=payload,
                normalized_payload=payload,
                status=ImportRecordStatus.VALID,
            )
        )
    db.commit()
    return batch


def test_transaction_commit_list_filters_detail_rbac_and_isolation(
    api_client: TestClient,
    session_factory,
) -> None:
    db = session_factory()
    try:
        ctx = _setup_workspace_users(db, "tx")
        ws = ctx["ws"]
        other_ws = ctx["other_ws"]
        analyst_h = _login_headers(api_client, ctx["analyst"].username, ws.id)
        reviewer_h = _login_headers(api_client, ctx["reviewer"].username, ws.id)
        other_h = _login_headers(api_client, ctx["admin"].username, other_ws.id)
        sa_h = _login_headers(api_client, ctx["super_admin"].username, ws.id)

        po_batch = _seed_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=ctx["analyst"].id,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-API-1",
                    "vendor_code_raw": "V-API",
                    "vendor_name_raw": "API Vendor",
                    "currency": "USD",
                    "total_amount": "150.00",
                    "order_date": "2026-07-01",
                    "line_number": 1,
                    "description": "Server Rack",
                    "quantity": "1",
                    "unit_price": "150.00",
                    "line_total": "150.00",
                }
            ],
        )

        # Reviewer cannot commit (403); Super Admin without membership cannot access (403)
        assert (
            api_client.post(
                f"/api/v1/imports/batches/{po_batch.id}/commit", headers=reviewer_h
            ).status_code
            == 403
        )
        assert api_client.get("/api/v1/transactions", headers=sa_h).status_code == 403

        # Analyst commits PO batch
        commit_resp = api_client.post(
            f"/api/v1/imports/batches/{po_batch.id}/commit", headers=analyst_h
        )
        assert commit_resp.status_code == 200, commit_resp.text
        assert commit_resp.json()["documents_created"] == 1

        # Reviewer can list & filter transactions
        list_resp = api_client.get(
            "/api/v1/transactions?document_type=purchase_order&search=PO-API-1",
            headers=reviewer_h,
        )
        assert list_resp.status_code == 200
        body = list_resp.json()
        assert body["total"] == 1
        po_id = body["items"][0]["id"]

        # Transaction detail includes lines & provenance without internal storage_key
        detail_resp = api_client.get(
            f"/api/v1/transactions/purchase_order/{po_id}",
            headers=reviewer_h,
        )
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert len(detail["lines"]) == 1
        assert len(detail["revisions"]) == 1
        assert len(detail["provenance"]) == 1
        assert "storage_key" not in str(detail["provenance"])

        # Cross-workspace isolation returns 404
        assert (
            api_client.get(
                f"/api/v1/transactions/purchase_order/{po_id}", headers=other_h
            ).status_code
            == 404
        )
        # Invalid document type returns 422
        assert (
            api_client.get(
                f"/api/v1/transactions/invalid_type/{po_id}", headers=reviewer_h
            ).status_code
            == 422
        )
    finally:
        db.close()


def test_vendor_resolution_and_change_set_apis_with_relink(
    api_client: TestClient,
    session_factory,
) -> None:
    db = session_factory()
    try:
        ctx = _setup_workspace_users(db, "res")
        ws = ctx["ws"]
        other_ws = ctx["other_ws"]
        analyst_h = _login_headers(api_client, ctx["analyst"].username, ws.id)
        reviewer_h = _login_headers(api_client, ctx["reviewer"].username, ws.id)

        # Seed Vendor in ws and Vendor in other_ws
        v1 = Vendor(
            workspace_id=ws.id,
            vendor_code="V-RES",
            canonical_name="Resolution Corp",
            normalized_name="resolution corp",
        )
        v_other = Vendor(
            workspace_id=other_ws.id,
            vendor_code="V-OTH",
            canonical_name="Other WS Vendor",
            normalized_name="other ws vendor",
        )
        db.add_all([v1, v_other])
        db.commit()

        # Commit PO-RES-1 and PO-RES-2
        b_po = _seed_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=ctx["analyst"].id,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-RES-1",
                    "vendor_code_raw": "V-RES",
                    "vendor_name_raw": "Resolution Corp",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "order_date": "2026-07-01",
                },
                {
                    "po_number": "PO-RES-2",
                    "vendor_code_raw": "V-RES",
                    "vendor_name_raw": "Resolution Corp",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "order_date": "2026-07-02",
                },
            ],
        )
        assert (
            api_client.post(
                f"/api/v1/imports/batches/{b_po.id}/commit", headers=analyst_h
            ).status_code
            == 200
        )

        # Batch with conflicting vendor code/name -> VendorResolutionCase
        b_amb = _seed_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=ctx["analyst"].id,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-RES-1",
                    "po_number_ref": "PO-RES-1",
                    "vendor_code_raw": "V-RES",
                    "vendor_name_raw": "Resolution Alias Name",
                    "receipt_date": "2026-07-05",
                }
            ],
        )
        assert (
            api_client.post(
                f"/api/v1/imports/batches/{b_amb.id}/commit", headers=analyst_h
            ).status_code
            == 200
        )

        cases_resp = api_client.get(
            "/api/v1/transactions/vendor-resolutions?status=pending", headers=reviewer_h
        )
        assert cases_resp.status_code == 200
        assert cases_resp.json()["total"] == 1
        case_id = cases_resp.json()["items"][0]["id"]

        # Reviewer cannot resolve (403); selecting vendor from other_ws fails (404)
        assert (
            api_client.post(
                f"/api/v1/transactions/vendor-resolutions/{case_id}/resolve",
                headers=reviewer_h,
                json={"action": "reject", "reason": "Denied"},
            ).status_code
            == 403
        )
        assert (
            api_client.post(
                f"/api/v1/transactions/vendor-resolutions/{case_id}/resolve",
                headers=analyst_h,
                json={
                    "action": "select_existing",
                    "vendor_id": str(v_other.id),
                    "reason": "Cross-ws attempt",
                },
            ).status_code
            == 404
        )

        # Analyst resolves vendor case with save_alias=True -> creates GR-RES-1 and links to PO-RES-1
        res_case = api_client.post(
            f"/api/v1/transactions/vendor-resolutions/{case_id}/resolve",
            headers=analyst_h,
            json={
                "action": "select_existing",
                "vendor_id": str(v1.id),
                "save_alias": True,
                "reason": "Confirmed alias",
            },
        )
        assert res_case.status_code == 200, res_case.text
        assert res_case.json()["status"] == "resolved"

        # Repeat resolution -> 409
        assert (
            api_client.post(
                f"/api/v1/transactions/vendor-resolutions/{case_id}/resolve",
                headers=analyst_h,
                json={"action": "reject", "reason": "Duplicate"},
            ).status_code
            == 409
        )

        # Submit changed GR-RES-1 pointing to PO-RES-2 -> DocumentChangeSet
        b_cs = _seed_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=ctx["analyst"].id,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-RES-1",
                    "po_number_ref": "PO-RES-2",
                    "vendor_code_raw": "V-RES",
                    "vendor_name_raw": "Resolution Corp",
                    "receipt_date": "2026-07-06",
                }
            ],
        )
        assert (
            api_client.post(
                f"/api/v1/imports/batches/{b_cs.id}/commit", headers=analyst_h
            ).status_code
            == 200
        )

        cs_list = api_client.get(
            "/api/v1/transactions/change-sets?status=pending", headers=reviewer_h
        )
        assert cs_list.status_code == 200
        assert cs_list.json()["total"] == 1
        cs_id = cs_list.json()["items"][0]["id"]

        cs_detail = api_client.get(
            f"/api/v1/transactions/change-sets/{cs_id}", headers=reviewer_h
        )
        assert cs_detail.status_code == 200
        assert "po_number_ref" in cs_detail.json()["diff_summary_json"]["header_changes"]

        # Accept change set -> updates revision to 2 AND re-links GR-RES-1 to PO-RES-2
        accept_resp = api_client.post(
            f"/api/v1/transactions/change-sets/{cs_id}/resolve",
            headers=analyst_h,
            json={"action": "accept", "reason": "PO reference corrected"},
        )
        assert accept_resp.status_code == 200, accept_resp.text
        assert accept_resp.json()["status"] == "accepted"

        gr_id = accept_resp.json()["goods_receipt_id"]
        gr_detail = api_client.get(
            f"/api/v1/transactions/goods_receipt/{gr_id}", headers=reviewer_h
        ).json()
        assert gr_detail["document"]["revision_number"] == 2
        assert gr_detail["document"]["reference_po"] == "PO-RES-2"
        assert any(
            h["matching_method"] == DocumentLinkMethod.RELINK.value
            for h in gr_detail["link_history"]
        )

        # Repeat accept -> 409 CHANGE_SET_ALREADY_RESOLVED
        assert (
            api_client.post(
                f"/api/v1/transactions/change-sets/{cs_id}/resolve",
                headers=analyst_h,
                json={"action": "reject", "reason": "Too late"},
            ).status_code
            == 409
        )
    finally:
        db.close()


def test_manual_linking_unlinking_m2n_and_audit_events(
    api_client: TestClient,
    session_factory,
) -> None:
    db = session_factory()
    try:
        ctx = _setup_workspace_users(db, "lnk")
        ws = ctx["ws"]
        analyst_h = _login_headers(api_client, ctx["analyst"].username, ws.id)
        reviewer_h = _login_headers(api_client, ctx["reviewer"].username, ws.id)

        # Seed PO, 2 GRs (with different vendor for mismatch test), and Invoice
        b_gr = _seed_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=ctx["analyst"].id,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-ML-1",
                    "vendor_name_raw": "Link Vendor",
                    "receipt_date": "2026-08-01",
                },
                {
                    "gr_number": "GR-ML-2",
                    "vendor_name_raw": "Link Vendor",
                    "receipt_date": "2026-08-02",
                },
                {
                    "gr_number": "GR-OTHER-V",
                    "vendor_name_raw": "Different Vendor",
                    "receipt_date": "2026-08-02",
                },
            ],
        )
        assert (
            api_client.post(
                f"/api/v1/imports/batches/{b_gr.id}/commit", headers=analyst_h
            ).status_code
            == 200
        )

        b_inv = _seed_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=ctx["analyst"].id,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-ML-1",
                    "vendor_name_raw": "Link Vendor",
                    "currency": "USD",
                    "total_amount": "300.00",
                    "invoice_date": "2026-08-05",
                }
            ],
        )
        assert (
            api_client.post(
                f"/api/v1/imports/batches/{b_inv.id}/commit", headers=analyst_h
            ).status_code
            == 200
        )

        txs = api_client.get("/api/v1/transactions", headers=reviewer_h).json()["items"]
        by_num = {t["document_number"]: t["id"] for t in txs}

        # Cross-vendor manual link rejected (400 VENDOR_MISMATCH)
        bad_link = api_client.post(
            "/api/v1/transactions/links/manual",
            headers=analyst_h,
            json={
                "link_type": DocumentLinkType.INVOICE_TO_GR.value,
                "source_document_id": by_num["INV-ML-1"],
                "target_document_id": by_num["GR-OTHER-V"],
                "reason": "Should fail",
            },
        )
        assert bad_link.status_code == 400
        assert bad_link.json()["error"]["code"] == "VENDOR_MISMATCH"

        # M:N manual links: link INV-ML-1 to GR-ML-1 and GR-ML-2
        for gr_num in ("GR-ML-1", "GR-ML-2"):
            ok_link = api_client.post(
                "/api/v1/transactions/links/manual",
                headers=analyst_h,
                json={
                    "link_type": DocumentLinkType.INVOICE_TO_GR.value,
                    "source_document_id": by_num["INV-ML-1"],
                    "target_document_id": by_num[gr_num],
                    "reason": f"Manual match {gr_num}",
                },
            )
            assert ok_link.status_code == 200
            assert ok_link.json()["status"] == DocumentLinkStatus.MANUALLY_LINKED.value

        detail = api_client.get(
            f"/api/v1/transactions/invoice/{by_num['INV-ML-1']}", headers=reviewer_h
        ).json()
        assert len(detail["invoice_gr_links"]) == 2

        # Unlink GR-ML-1 -> 1 link remains, state stays MANUALLY_LINKED
        unlink_one = api_client.post(
            "/api/v1/transactions/links/unlink",
            headers=analyst_h,
            json={
                "link_type": DocumentLinkType.INVOICE_TO_GR.value,
                "source_document_id": by_num["INV-ML-1"],
                "target_document_id": by_num["GR-ML-1"],
                "reason": "Wrong receipt",
            },
        )
        assert unlink_one.status_code == 200
        assert unlink_one.json()["status"] == DocumentLinkStatus.MANUALLY_LINKED.value

        # SecurityAuditLog recorded manual link and unlink events
        audit_events = db.scalars(
            select(SecurityAuditLog.event_type).where(
                SecurityAuditLog.workspace_id == ws.id
            )
        ).all()
        assert "transaction.manual_link_created" in audit_events
        assert "transaction.manual_unlink" in audit_events
    finally:
        db.close()


def test_adversarial_change_set_invoice_gr_ref_relink_and_stale_revision(
    api_client: TestClient,
    session_factory,
) -> None:
    db = session_factory()
    try:
        ctx = _setup_workspace_users(db, "adv_relink")
        ws = ctx["ws"]
        analyst_h = _login_headers(api_client, ctx["analyst"].username, ws.id)
        reviewer_h = _login_headers(api_client, ctx["reviewer"].username, ws.id)

        b_gr = _seed_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=ctx["analyst"].id,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-RL-A",
                    "vendor_name_raw": "Relink Vendor",
                    "receipt_date": "2026-09-01",
                },
                {
                    "gr_number": "GR-RL-B",
                    "vendor_name_raw": "Relink Vendor",
                    "receipt_date": "2026-09-02",
                },
            ],
        )
        assert (
            api_client.post(
                f"/api/v1/imports/batches/{b_gr.id}/commit", headers=analyst_h
            ).status_code
            == 200
        )

        b_inv = _seed_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=ctx["analyst"].id,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-RL-1",
                    "gr_number_ref": "GR-RL-A",
                    "vendor_name_raw": "Relink Vendor",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "invoice_date": "2026-09-05",
                }
            ],
        )
        assert (
            api_client.post(
                f"/api/v1/imports/batches/{b_inv.id}/commit", headers=analyst_h
            ).status_code
            == 200
        )

        txs = api_client.get("/api/v1/transactions", headers=reviewer_h).json()["items"]
        by_num = {t["document_number"]: t["id"] for t in txs}

        # Change set updates gr_number_ref from GR-RL-A to GR-RL-B
        b_cs = _seed_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=ctx["analyst"].id,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-RL-1",
                    "gr_number_ref": "GR-RL-B",
                    "vendor_name_raw": "Relink Vendor",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "invoice_date": "2026-09-05",
                }
            ],
        )
        assert (
            api_client.post(
                f"/api/v1/imports/batches/{b_cs.id}/commit", headers=analyst_h
            ).status_code
            == 200
        )
        cs_id = api_client.get(
            "/api/v1/transactions/change-sets?status=pending", headers=reviewer_h
        ).json()["items"][0]["id"]

        accept = api_client.post(
            f"/api/v1/transactions/change-sets/{cs_id}/resolve",
            headers=analyst_h,
            json={"action": "accept", "reason": "Corrected GR reference"},
        )
        assert accept.status_code == 200, accept.text

        detail = api_client.get(
            f"/api/v1/transactions/invoice/{by_num['INV-RL-1']}", headers=reviewer_h
        ).json()
        assert len(detail["invoice_gr_links"]) == 1
        assert detail["invoice_gr_links"][0]["goods_receipt_id"] == by_num["GR-RL-B"]

        # Stale change set check: create another change set at rev 2, bump rev to 3, then accept -> 409 STALE_CHANGE_SET
        b_cs2 = _seed_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=ctx["analyst"].id,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-RL-1",
                    "gr_number_ref": "GR-RL-B",
                    "vendor_name_raw": "Relink Vendor",
                    "currency": "USD",
                    "total_amount": "125.00",
                    "invoice_date": "2026-09-05",
                }
            ],
        )
        assert (
            api_client.post(
                f"/api/v1/imports/batches/{b_cs2.id}/commit", headers=analyst_h
            ).status_code
            == 200
        )
        cs2_id = api_client.get(
            "/api/v1/transactions/change-sets?status=pending", headers=reviewer_h
        ).json()["items"][0]["id"]

        from app.models import Invoice as InvoiceModel

        inv_row = db.get(InvoiceModel, uuid.UUID(by_num["INV-RL-1"]))
        assert inv_row is not None
        inv_row.revision_number = 3
        db.commit()

        stale = api_client.post(
            f"/api/v1/transactions/change-sets/{cs2_id}/resolve",
            headers=analyst_h,
            json={"action": "accept", "reason": "Should fail as stale"},
        )
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "STALE_CHANGE_SET"
    finally:
        db.close()


def test_adversarial_vendor_case_multi_docs_and_manual_overwrite_guard(
    api_client: TestClient,
    session_factory,
) -> None:
    db = session_factory()
    try:
        ctx = _setup_workspace_users(db, "adv_multi")
        ws = ctx["ws"]
        analyst_h = _login_headers(api_client, ctx["analyst"].username, ws.id)
        reviewer_h = _login_headers(api_client, ctx["reviewer"].username, ws.id)

        # Seed existing vendor with code V-EXIST so conflicting name triggers VendorResolutionCase
        existing_v = Vendor(
            workspace_id=ws.id,
            vendor_code="V-EXIST",
            canonical_name="Existing Vendor",
            normalized_name="existing vendor",
        )
        db.add(existing_v)
        db.commit()

        # Batch with TWO distinct POs sharing the same conflicting vendor signal
        b_multi = _seed_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=ctx["analyst"].id,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-MULTI-1",
                    "vendor_code_raw": "V-EXIST",
                    "vendor_name_raw": "Brand New Entity",
                    "currency": "USD",
                    "total_amount": "50.00",
                    "order_date": "2026-09-10",
                },
                {
                    "po_number": "PO-MULTI-2",
                    "vendor_code_raw": "V-EXIST",
                    "vendor_name_raw": "Brand New Entity",
                    "currency": "USD",
                    "total_amount": "75.00",
                    "order_date": "2026-09-11",
                },
            ],
        )
        assert (
            api_client.post(
                f"/api/v1/imports/batches/{b_multi.id}/commit", headers=analyst_h
            ).status_code
            == 200
        )

        case_id = api_client.get(
            "/api/v1/transactions/vendor-resolutions?status=pending", headers=reviewer_h
        ).json()["items"][0]["id"]

        resolve = api_client.post(
            f"/api/v1/transactions/vendor-resolutions/{case_id}/resolve",
            headers=analyst_h,
            json={
                "action": "create_new",
                "canonical_name": "Brand New Entity",
                "vendor_code": "V-BRANDNEW",
                "reason": "Separate legal entity",
            },
        )
        assert resolve.status_code == 200, resolve.text

        pos = api_client.get(
            "/api/v1/transactions?document_type=purchase_order", headers=reviewer_h
        ).json()["items"]
        po_nums = {p["document_number"]: p["id"] for p in pos}
        assert {"PO-MULTI-1", "PO-MULTI-2"}.issubset(po_nums.keys())

        # Manual overwrite guard: link GR to PO-MULTI-1, then try linking to PO-MULTI-2 without unlinking -> 409
        b_gr = _seed_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=ctx["analyst"].id,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-GUARD-1",
                    "vendor_code_raw": "V-BRANDNEW",
                    "vendor_name_raw": "Brand New Entity",
                    "receipt_date": "2026-09-12",
                }
            ],
        )
        assert (
            api_client.post(
                f"/api/v1/imports/batches/{b_gr.id}/commit", headers=analyst_h
            ).status_code
            == 200
        )
        gr_id = api_client.get(
            "/api/v1/transactions?document_type=goods_receipt&search=GR-GUARD-1",
            headers=reviewer_h,
        ).json()["items"][0]["id"]

        assert (
            api_client.post(
                "/api/v1/transactions/links/manual",
                headers=analyst_h,
                json={
                    "link_type": DocumentLinkType.GR_TO_PO.value,
                    "source_document_id": gr_id,
                    "target_document_id": po_nums["PO-MULTI-1"],
                    "reason": "Initial manual link",
                },
            ).status_code
            == 200
        )
        overwrite = api_client.post(
            "/api/v1/transactions/links/manual",
            headers=analyst_h,
            json={
                "link_type": DocumentLinkType.GR_TO_PO.value,
                "source_document_id": gr_id,
                "target_document_id": po_nums["PO-MULTI-2"],
                "reason": "Silent overwrite attempt",
            },
        )
        assert overwrite.status_code == 409
        assert overwrite.json()["error"]["code"] == "ALREADY_MANUALLY_LINKED"
    finally:
        db.close()
