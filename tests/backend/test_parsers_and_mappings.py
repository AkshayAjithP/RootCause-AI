"""Unit and PostgreSQL integration tests for M03 WP-03 parsing and column mapping."""

from __future__ import annotations

import io
import os
import sys
import uuid
import zipfile
from datetime import date, datetime
from pathlib import Path

import openpyxl
import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, IntegrityError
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
    ColumnMapping,
    FinancialDocumentType,
    ImportBatch,
    ImportBatchStatus,
    ImportRecord,
    SecurityAuditLog,
    User,
    Workspace,
    WorkspaceMembership,
    WorkspaceRole,
)
from app.services.parsers.csv_parser import parse_csv_stream  # noqa: E402
from app.services.parsers.header_detection import detect_header_row  # noqa: E402
from app.services.parsers.mapping_engine import suggest_column_mappings  # noqa: E402
from app.services.parsers.models import ParsedColumn  # noqa: E402
from app.services.parsers.xlsx_parser import (  # noqa: E402
    _inspect_sheet_xml_markers,
    parse_xlsx_stream,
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
        pytest.fail(f"Non-local host '{parsed.host}'.")
    if (parsed.database or "") not in _ALLOWED_DATABASES:
        pytest.fail(f"Unapproved database '{parsed.database}'.")
    return raw


@pytest.fixture(scope="module")
def pg_engine():
    db_url = _require_isolated_test_db_url()
    engine = create_engine(db_url)
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    with engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
        conn.commit()
    yield engine
    engine.dispose()


@pytest.fixture()
def session_factory(pg_engine):
    return sessionmaker(bind=pg_engine, autocommit=False, autoflush=False)


@pytest.fixture()
def db_session(session_factory):
    session: Session = session_factory()
    try:
        session.execute(
            text(
                "TRUNCATE TABLE import_files, import_batches, column_mappings, "
                "security_audit_logs, auth_sessions, workspace_memberships, workspaces, users "
                "RESTART IDENTITY CASCADE"
            )
        )
        session.commit()
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def storage_root(tmp_path: Path) -> Path:
    root = tmp_path / "private_uploads"
    root.mkdir(parents=True, exist_ok=True)
    return root


@pytest.fixture()
def client(
    session_factory,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    rate_limiter.reset()
    if not os.environ.get("JWT_SECRET_KEY"):
        monkeypatch.setenv(
            "JWT_SECRET_KEY",
            "wp03-test-secret-key-at-least-32-characters-long",
        )
    monkeypatch.setenv("STORAGE_PROVIDER", "local")
    monkeypatch.setenv("LOCAL_STORAGE_ROOT", str(storage_root))
    get_settings.cache_clear()

    app = create_app()

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client

    get_settings.cache_clear()


def _create_user_and_login(
    client: TestClient,
    db: Session,
    *,
    username: str,
    email: str,
    is_super_admin: bool = False,
) -> tuple[User, str]:
    password = "StrongTestPassword!123"
    user = User(
        username=username,
        email=email,
        full_name=f"{username} Full",
        password_hash=hash_password(password),
        is_super_admin=is_super_admin,
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    res = client.post(
        "/api/v1/auth/login",
        json={"identifier": username, "password": password},
    )
    assert res.status_code == 200, res.text
    return user, res.json()["access_token"]


def _create_workspace_with_member(
    db: Session,
    *,
    name: str,
    slug: str,
    user: User,
    role: WorkspaceRole,
) -> Workspace:
    ws = Workspace(name=name, slug=slug, is_active=True, created_by_user_id=user.id)
    db.add(ws)
    db.flush()
    db.add(
        WorkspaceMembership(
            workspace_id=ws.id,
            user_id=user.id,
            role=role,
            is_active=True,
        )
    )
    db.commit()
    db.refresh(ws)
    return ws


# ---------------------------------------------------------------------------
# Unit tests: CSV Parser
# ---------------------------------------------------------------------------


def test_csv_parser_bom_multiline_quotes_duplicates_and_physical_lines():
    csv_text = (
        "\ufeff"
        "invoice_no;vendor_name;amount;amount;notes\r\n"
        '"INV-1";"Acme; ""Corp""";100.50;100.50;"Line 1\r\nLine 2"\r\n'
        ";;;;\r\n"
        '"INV-2";"Beta LLC";250.00\r\n'
    )
    stream = io.BytesIO(csv_text.encode("utf-8"))
    result = parse_csv_stream(stream, file_id=uuid.uuid4())

    assert result.delimiter == ";"
    assert result.encoding in ("utf-8-sig", "utf-8")
    assert [c.display_name for c in result.columns] == [
        "invoice_no",
        "vendor_name",
        "amount",
        "amount (2)",
        "notes",
    ]
    assert result.total_data_rows == 2
    assert result.empty_row_count == 1
    assert result.preview_rows[0].source_row_number == 2
    assert result.preview_rows[0].cells["notes"] == "Line 1\r\nLine 2"
    # Second data row starts on physical line 5 (line 2-3 was multiline, line 4 was empty)
    assert result.preview_rows[1].source_row_number == 5
    assert result.preview_rows[1].has_column_mismatch is True
    warning_codes = {w.code for w in result.warnings}
    assert "DUPLICATE_HEADER" in warning_codes
    assert "INCONSISTENT_COLUMN_COUNT" in warning_codes


def test_csv_parser_cp1252_tab_delimiter_and_header_only():
    cp1252_bytes = "vendor_name\tamount\ncafé supplier\t99.00\n".encode("cp1252")
    res = parse_csv_stream(io.BytesIO(cp1252_bytes), file_id=uuid.uuid4())
    assert res.encoding == "cp1252"
    assert res.delimiter == "\t"
    assert res.preview_rows[0].cells["vendor_name"] == "café supplier"

    header_only = parse_csv_stream(io.BytesIO(b"po_number,amount\n"), file_id=uuid.uuid4())
    assert header_only.total_data_rows == 0
    assert any(w.code == "NO_DATA_ROWS" for w in header_only.warnings)


def test_csv_parser_row_limit():
    rows = "a,b\n" + "".join(f"{i},x\n" for i in range(15))
    res = parse_csv_stream(io.BytesIO(rows.encode("utf-8")), file_id=uuid.uuid4(), max_parse_rows=10)
    assert res.total_data_rows == 10
    assert any(w.code == "ROW_LIMIT_EXCEEDED" for w in res.warnings)


# ---------------------------------------------------------------------------
# Unit tests: XLSX Parser
# ---------------------------------------------------------------------------


def _build_complex_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    empty_ws = wb.active
    empty_ws.title = "EmptySheet"

    hidden_ws = wb.create_sheet("HiddenConfig")
    hidden_ws.sheet_state = "hidden"
    hidden_ws.append(["key", "value"])
    hidden_ws.append(["env", "staging"])

    data_ws = wb.create_sheet("Invoices")
    data_ws.append(["Monthly Invoice Export"])
    data_ws.append([])
    data_ws.append(["Invoice No", "Vendor Name", "Currency", "Total Amount", "Invoice Date", "Total Amount"])
    data_ws.append(["INV-001", "Acme Corp", "USD", "=100+20", date(2026, 12, 1), 120])
    data_ws.append(["INV-002", "Beta Inc", "EUR", 300.5, datetime(2026, 12, 2, 10, 30), 300.5])
    data_ws.merge_cells("A1:F1")

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_xlsx_parser_worksheets_merged_formulas_dates_and_limits():
    xlsx_bytes = _build_complex_xlsx()
    res = parse_xlsx_stream(
        io.BytesIO(xlsx_bytes),
        file_id=uuid.uuid4(),
        header_detector=lambda rows: detect_header_row(rows, document_type=FinancialDocumentType.INVOICE),
    )

    assert len(res.worksheets) == 3
    assert res.worksheets[0].is_empty is True
    assert res.worksheets[1].is_hidden is True
    assert res.selected_worksheet == "Invoices"
    assert res.header_detection.selected_row_number == 3
    assert res.header_detection.confidence == "high"
    assert [c.display_name for c in res.columns] == [
        "Invoice No",
        "Vendor Name",
        "Currency",
        "Total Amount",
        "Invoice Date",
        "Total Amount (2)",
    ]
    assert res.total_data_rows == 2
    assert res.preview_rows[0].cells["Invoice Date"] == "2026-12-01T00:00:00"
    warning_codes = {w.code for w in res.warnings}
    assert "DUPLICATE_HEADER" in warning_codes
    assert "MERGED_CELLS_DETECTED" in warning_codes
    assert "FORMULAS_DETECTED" in warning_codes

    # Selecting hidden sheet emits warning
    hidden_res = parse_xlsx_stream(io.BytesIO(xlsx_bytes), file_id=uuid.uuid4(), worksheet_name="HiddenConfig")
    assert any(w.code == "HIDDEN_WORKSHEET_SELECTED" for w in hidden_res.warnings)

    # Corrupted workbook rejected
    from app.core.exceptions import BadRequestException

    with pytest.raises(BadRequestException):
        parse_xlsx_stream(io.BytesIO(b"corrupted"), file_id=uuid.uuid4())


def _build_custom_ooxml_zip(
    *,
    sheet_name: str,
    sheet_target: str,
    sheet_archive_path: str,
    sheet_xml_bytes: bytes,
    corrupt_rels: bool = False,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            f'<Override PartName="/{sheet_archive_path}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{sheet_name}" sheetId="5" r:id="rId9"/></sheets>'
            "</workbook>",
        )
        if corrupt_rels:
            zf.writestr("xl/_rels/workbook.xml.rels", "<not-valid-xml")
        else:
            zf.writestr(
                "xl/_rels/workbook.xml.rels",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'<Relationship Id="rId9" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="{sheet_target}"/>'
                "</Relationships>",
            )
        zf.writestr(sheet_archive_path, sheet_xml_bytes)
    return buf.getvalue()


def test_xlsx_xml_markers_beyond_2mb_and_split_across_64kb_chunk():
    # 1) Markers placed after > 2.2 MB of compressible <sheetData> rows
    padding_row = '<row r="2"><c r="A2" t="inlineStr"><is><t>pad</t></is></c></row>'
    pad_count = (2_300_000 // len(padding_row)) + 1
    large_sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        '<row r="1"><c r="A1" t="inlineStr"><is><t>col</t></is></c></row>'
        + (padding_row * pad_count)
        + '<row r="99999"><c r="A99999"><f>1+1</f><v>2</v></c></row>'
        "</sheetData>"
        '<mergeCells count="1"><mergeCell ref="A1:B1"/></mergeCells>'
        "</worksheet>"
    ).encode("utf-8")

    zip_bytes = _build_custom_ooxml_zip(
        sheet_name="ReorderedSheet",
        sheet_target="worksheets/sheet5.xml",
        sheet_archive_path="xl/worksheets/sheet5.xml",
        sheet_xml_bytes=large_sheet_xml,
    )
    inspected = _inspect_sheet_xml_markers(io.BytesIO(zip_bytes), "ReorderedSheet")
    assert inspected.relationship_unavailable is False
    assert inspected.has_merged_cells is True
    assert inspected.has_formulas is True
    assert inspected.scan_truncated is False

    # 2) Marker split right across a 64 KB chunk boundary (65536 bytes)
    prefix = b'<?xml version="1.0"?><worksheet><sheetData>' + (b" " * (65536 - 46))
    # Place "<mergeCells" starting 5 bytes before 65536 so it straddles the 64 KB boundary
    split_xml = prefix + b'<mergeCells count="1"/><f>1+1</f></sheetData></worksheet>'
    split_zip = _build_custom_ooxml_zip(
        sheet_name="SplitBoundary",
        sheet_target="/xl/worksheets/sheet7.xml",
        sheet_archive_path="xl/worksheets/sheet7.xml",
        sheet_xml_bytes=split_xml,
    )
    split_res = _inspect_sheet_xml_markers(io.BytesIO(split_zip), "SplitBoundary")
    assert split_res.has_merged_cells is True
    assert split_res.has_formulas is True

    # 3) Truncated scan emits scan_truncated=True instead of silent negative
    trunc_res = _inspect_sheet_xml_markers(
        io.BytesIO(split_zip),
        "SplitBoundary",
        max_inspect_bytes=1024,
        chunk_size=512,
    )
    assert trunc_res.scan_truncated is True


def test_xlsx_parser_non_sequential_sheet_path_and_malformed_rels():
    # Sheet at xl/worksheets/sheet5.xml (index 0, but filename is sheet5.xml)
    sheet_xml = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        b"<sheetData>"
        b'<row r="1"><c r="A1" t="inlineStr"><is><t>invoice_no</t></is></c></row>'
        b'<row r="2"><c r="A2" t="inlineStr"><is><t>INV-5</t></is></c></row>'
        b"</sheetData>"
        b'<mergeCells count="1"><mergeCell ref="A1:A1"/></mergeCells>'
        b"</worksheet>"
    )
    non_seq_zip = _build_custom_ooxml_zip(
        sheet_name="OnlyRemaining",
        sheet_target="worksheets/sheet5.xml",
        sheet_archive_path="xl/worksheets/sheet5.xml",
        sheet_xml_bytes=sheet_xml,
    )
    parsed = parse_xlsx_stream(io.BytesIO(non_seq_zip), file_id=uuid.uuid4())
    assert parsed.selected_worksheet == "OnlyRemaining"
    assert any(w.code == "MERGED_CELLS_DETECTED" for w in parsed.warnings)

    # Malformed .rels is handled safely by _inspect_sheet_xml_markers and rejected cleanly by parse_xlsx_stream
    bad_rels_zip = _build_custom_ooxml_zip(
        sheet_name="OnlyRemaining",
        sheet_target="worksheets/sheet5.xml",
        sheet_archive_path="xl/worksheets/sheet5.xml",
        sheet_xml_bytes=sheet_xml,
        corrupt_rels=True,
    )
    bad_inspect = _inspect_sheet_xml_markers(io.BytesIO(bad_rels_zip), "OnlyRemaining")
    assert bad_inspect.relationship_unavailable is True

    from app.core.exceptions import BadRequestException

    with pytest.raises(BadRequestException) as exc_info:
        parse_xlsx_stream(io.BytesIO(bad_rels_zip), file_id=uuid.uuid4())
    assert exc_info.value.code == "MALFORMED_FILE"


# ---------------------------------------------------------------------------
# Unit tests: Header Detection & Mapping Engine
# ---------------------------------------------------------------------------


def test_header_detection_low_confidence_for_numeric_rows():
    res = detect_header_row(
        [(1, ["100", "200.50", "2026-01-01"]), (2, ["101", "300.00", "2026-01-02"])],
        document_type=FinancialDocumentType.INVOICE,
    )
    assert res.confidence == "low"


def test_mapping_engine_deterministic_tiers_ambiguity_and_conflicts():
    cols = [
        ParsedColumn(0, "invoice_number", "invoice_number", False, False),
        ParsedColumn(1, "VENDOR_NAME_RAW", "VENDOR_NAME_RAW", False, False),
        ParsedColumn(2, "Currency Code", "Currency Code", False, False),
        ParsedColumn(3, "Supplier Name", "Supplier Name", False, False),  # competes with vendor_name_raw
        ParsedColumn(4, "Notes", "Notes", False, False),
    ]
    suggestions = suggest_column_mappings(cols, document_type=FinancialDocumentType.INVOICE)
    by_col = {s.source_column: s for s in suggestions}

    assert by_col["invoice_number"].suggested_canonical_field == "invoice_number"
    assert by_col["invoice_number"].match_method == "exact"
    assert by_col["VENDOR_NAME_RAW"].suggested_canonical_field == "vendor_name_raw"
    assert by_col["VENDOR_NAME_RAW"].match_method == "case_insensitive"
    assert by_col["Currency Code"].suggested_canonical_field == "currency"
    assert by_col["Currency Code"].match_method == "normalized_alias"
    # Second column competing for vendor_name_raw must not be auto-assigned
    assert by_col["Supplier Name"].suggested_canonical_field is None
    assert by_col["Supplier Name"].match_method == "ambiguous"
    assert by_col["Notes"].suggested_canonical_field is None
    assert by_col["Notes"].match_method == "unmapped"


# ---------------------------------------------------------------------------
# Integration tests: ColumnMapping DB constraints, API, templates & RBAC
# ---------------------------------------------------------------------------


def test_column_mapping_template_constraints(db_session: Session):
    user = User(
        username="schema_u",
        email="schema_u@example.com",
        full_name="Schema User",
        password_hash=hash_password("StrongPass!123"),
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()
    ws = Workspace(name="WS Schema", slug="ws-schema", is_active=True, created_by_user_id=user.id)
    db_session.add(ws)
    db_session.commit()

    # Non-template allows name=None (no fake generated names)
    m1 = ColumnMapping(
        workspace_id=ws.id,
        created_by_user_id=user.id,
        document_type=FinancialDocumentType.INVOICE,
        name=None,
        mapping_json={"field_mappings": {}},
        is_template=False,
        is_default=False,
    )
    db_session.add(m1)
    db_session.commit()

    # Template without name violates ck_column_mappings_template_requires_name
    m_bad = ColumnMapping(
        workspace_id=ws.id,
        created_by_user_id=user.id,
        document_type=FinancialDocumentType.INVOICE,
        name=None,
        mapping_json={"field_mappings": {}},
        is_template=True,
        is_default=False,
    )
    db_session.add(m_bad)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_parse_mapping_templates_permissions_and_isolation(
    client: TestClient,
    db_session: Session,
):
    analyst, analyst_token = _create_user_and_login(
        client, db_session, username="m_analyst", email="m_analyst@example.com"
    )
    reviewer, reviewer_token = _create_user_and_login(
        client, db_session, username="m_reviewer", email="m_reviewer@example.com"
    )
    super_u, super_token = _create_user_and_login(
        client, db_session, username="m_super", email="m_super@example.com", is_super_admin=True
    )

    ws_a = _create_workspace_with_member(
        db_session, name="WS A", slug="ws-a", user=analyst, role=WorkspaceRole.ANALYST
    )
    db_session.add(
        WorkspaceMembership(workspace_id=ws_a.id, user_id=reviewer.id, role=WorkspaceRole.REVIEWER, is_active=True)
    )
    ws_b = _create_workspace_with_member(
        db_session, name="WS B", slug="ws-b", user=super_u, role=WorkspaceRole.WORKSPACE_ADMIN
    )
    db_session.commit()

    headers_a = {"Authorization": f"Bearer {analyst_token}", "X-Workspace-ID": str(ws_a.id)}
    headers_rev = {"Authorization": f"Bearer {reviewer_token}", "X-Workspace-ID": str(ws_a.id)}
    headers_b = {"Authorization": f"Bearer {super_token}", "X-Workspace-ID": str(ws_b.id)}

    csv_payload = (
        b"Invoice No,Vendor Name,Currency,Total Amount,Invoice Date,Notes\n"
        b"INV-10,Acme,USD,500.00,2026-12-01,Approved\n"
    )
    up1 = client.post(
        "/api/v1/imports/batches",
        headers=headers_a,
        data={"document_type": "invoice"},
        files=[("files", ("file1.csv", csv_payload, "text/csv"))],
    )
    assert up1.status_code == 201
    batch1 = up1.json()["batch"]
    file1_id = batch1["files"][0]["id"]

    # Parse file (both Analyst and Reviewer allowed)
    parse_res = client.post(f"/api/v1/imports/files/{file1_id}/parse", headers=headers_rev)
    assert parse_res.status_code == 200, parse_res.text
    parsed = parse_res.json()
    assert parsed["header_detection"]["selected_row_number"] == 1
    assert parsed["total_data_rows"] == 1
    assert "storage_key" not in parse_res.text

    # Cross-workspace parse -> 404
    assert client.post(f"/api/v1/imports/files/{file1_id}/parse", headers=headers_b).status_code == 404

    # Reviewer cannot save mapping -> 403
    valid_mapping = {
        "header_row_number": 1,
        "field_mappings": {
            "invoice_number": "Invoice No",
            "vendor_name_raw": "Vendor Name",
            "currency": "Currency",
            "total_amount": "Total Amount",
            "invoice_date": "Invoice Date",
        },
    }
    assert (
        client.put(
            f"/api/v1/imports/files/{file1_id}/mapping",
            headers=headers_rev,
            json=valid_mapping,
        ).status_code
        == 403
    )

    # Save file-specific mapping (NOT a template)
    save_file_only = client.put(
        f"/api/v1/imports/files/{file1_id}/mapping",
        headers=headers_a,
        json=valid_mapping,
    )
    assert save_file_only.status_code == 200, save_file_only.text
    assert save_file_only.json()["is_template"] is False
    assert save_file_only.json()["template_name"] is None
    assert save_file_only.json()["unmapped_columns"] == ["Notes"]

    # Template list should still be empty (non-template must NOT appear)
    assert client.get("/api/v1/imports/mappings", headers=headers_a).json()["total"] == 0

    # Save as reusable template
    save_tmpl = client.put(
        f"/api/v1/imports/files/{file1_id}/mapping",
        headers=headers_a,
        json={**valid_mapping, "save_as_template_name": "Standard ERP Invoice", "is_default": True},
    )
    assert save_tmpl.status_code == 200, save_tmpl.text
    tmpl_id = save_tmpl.json()["id"]
    assert save_tmpl.json()["is_template"] is True
    assert save_tmpl.json()["template_name"] == "Standard ERP Invoice"

    # Line-level validation: mapping one line field requires the rest
    partial_line = client.put(
        f"/api/v1/imports/files/{file1_id}/mapping",
        headers=headers_a,
        json={
            "header_row_number": 1,
            "field_mappings": {**valid_mapping["field_mappings"], "line_number": "Notes"},
        },
    )
    assert partial_line.status_code == 400
    assert partial_line.json()["error"]["code"] == "MISSING_REQUIRED_LINE_MAPPINGS"

    # Upload a second file with a completely different filename but identical columns -> template offered!
    up2 = client.post(
        "/api/v1/imports/batches",
        headers=headers_a,
        data={"document_type": "invoice"},
        files=[("files", ("different_name_december.csv", csv_payload, "text/csv"))],
    )
    file2_id = up2.json()["batch"]["files"][0]["id"]
    parse2 = client.post(f"/api/v1/imports/files/{file2_id}/parse", headers=headers_a).json()
    assert len(parse2["matching_templates"]) == 1
    assert parse2["matching_templates"][0]["template"]["id"] == tmpl_id
    assert parse2["matching_templates"][0]["is_exact_structure_match"] is True

    # Referenced template cannot be deleted -> 409
    assert client.delete(f"/api/v1/imports/mappings/{tmpl_id}", headers=headers_a).status_code == 409

    # Cross-workspace template list/delete -> empty / 404
    assert client.get("/api/v1/imports/mappings", headers=headers_b).json()["total"] == 0
    assert client.delete(f"/api/v1/imports/mappings/{tmpl_id}", headers=headers_b).status_code == 404

    # Batch status remains pending and zero ImportRecord rows created
    batch_obj = db_session.get(ImportBatch, uuid.UUID(batch1["id"]))
    assert batch_obj is not None and batch_obj.status == ImportBatchStatus.PENDING
    assert db_session.scalar(select(ImportRecord)) is None

    # Audit log recorded
    assert (
        db_session.scalar(
            select(SecurityAuditLog).where(
                SecurityAuditLog.workspace_id == ws_a.id,
                SecurityAuditLog.event_type == "import.mapping_saved",
            )
        )
        is not None
    )
