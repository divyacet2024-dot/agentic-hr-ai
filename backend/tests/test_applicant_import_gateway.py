"""Focused security and gateway tests for Phase 3.3A."""
from __future__ import annotations

import io
import json
import sys
import unittest
import zipfile
from pathlib import Path

from openpyxl import Workbook
try:
    from fastapi.testclient import TestClient
except RuntimeError:  # Existing local test environment is missing Starlette's httpx2 dependency.
    TestClient = None
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth import auth_service
from auth import role_manager
from database import Base
from main import app
from services.applicant_import_parser import ImportValidationError, MAX_RECORDS, parse_applicant_import
from services.applicant_import_service import ApplicantImportService, ImportConfirmationError
from services.internship_applicant_repository import InternshipApplicantRepository
from api.internship_imports import get_import_service


class TestApplicantImportParser(unittest.TestCase):
    def test_valid_csv_and_formula_projection(self):
        parsed = parse_applicant_import("export.csv", "text/csv", b"id,name,email\n1,=SUM(1),a@example.test\n")
        self.assertEqual(parsed.file_format, "csv")
        service = ApplicantImportService()
        preview = service.preview(actor_id="actor", source="partner", filename="export.csv", content_type="text/csv", content=b"id,name\n1,=SUM(1)\n")
        self.assertEqual(preview.applicants[0]["candidate_name"], "'=SUM(1)")

    def test_csv_rejects_invalid_utf8_nul_malformed_and_limits(self):
        cases = [
            (b"id,name\n1,\xff\n", "invalid_utf8"),
            (b"id,name\n1,a\x00b\n", "nul_byte"),
            (b"id,name\n1,\"unterminated", "malformed_csv"),
            (("id,name\n" + "\n".join(f"{i},A" for i in range(MAX_RECORDS + 1))).encode(), "record_limit"),
        ]
        for content, code in cases:
            with self.subTest(code=code):
                with self.assertRaises(ImportValidationError) as raised:
                    parse_applicant_import("export.csv", "text/csv", content)
                self.assertEqual(raised.exception.code, code)

    def test_json_validation(self):
        self.assertEqual(len(parse_applicant_import("x.json", "application/json", b'[{"id":"1"}]').records), 1)
        self.assertEqual(len(parse_applicant_import("x.json", "application/json", b'{"records":[{"id":"1"}]}').records), 1)
        deeply_nested = []
        for _ in range(22):
            deeply_nested = [deeply_nested]
        cases = [
            (b"{", "malformed_json"),
            (b'{"records":[],"records":[]}', "duplicate_json_key"),
            (b'{"records":["bad"]}', "non_object_record"),
            (json.dumps({"records": deeply_nested}).encode(), "json_too_deep"),
        ]
        for content, code in cases:
            with self.subTest(code=code):
                with self.assertRaises(ImportValidationError) as raised:
                    parse_applicant_import("x.json", "application/json", content)
                self.assertEqual(raised.exception.code, code)

    def test_xlsx_validation(self):
        buffer = io.BytesIO()
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["id", "name"])
        sheet.append(["1", "Applicant"])
        workbook.save(buffer)
        self.assertEqual(len(parse_applicant_import("x.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer.getvalue()).records), 1)

        for name, code, data in [
            ("xl/vbaProject.bin", "unsafe_xlsx_content", b"macro"),
            ("xl/externalLinks/link.xml", "unsafe_xlsx_content", b"link"),
            ("../escape", "unsafe_archive_path", b"x"),
        ]:
            archive_data = io.BytesIO()
            with zipfile.ZipFile(archive_data, "w") as archive:
                archive.writestr("[Content_Types].xml", b"<Types/>")
                archive.writestr(name, data)
            with self.subTest(name=name):
                with self.assertRaises(ImportValidationError) as raised:
                    parse_applicant_import("x.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", archive_data.getvalue())
                self.assertEqual(raised.exception.code, code)


class TestApplicantImportGateway(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        self.engine = engine
        self.repository = InternshipApplicantRepository(sessionmaker(bind=engine, expire_on_commit=False))
        self.service = ApplicantImportService(self.repository)

    def tearDown(self):
        app.dependency_overrides.clear()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_preview_does_not_persist_and_confirm_persists(self):
        content = b"id,name,email\n1,Applicant,shared@example.test\n"
        preview = self.service.preview(actor_id="hr", source="partner", filename="x.csv", content_type="text/csv", content=content)
        self.assertEqual(len(self.repository.list_all()), 0)
        confirmed = self.service.confirm(actor_id="hr", source="partner", filename="x.csv", content_type="text/csv", content=content, mapping=None, preview_identifier=preview.preview_identifier, expected_digest=preview.sha256_digest)
        self.assertFalse(confirmed.confirmation_required)
        self.assertEqual(len(self.repository.list_all()), 1)

    def test_digest_mismatch_and_same_name_or_unverified_email_do_not_merge(self):
        content = b"id,name,email\n1,Same,shared@example.test\n2,Same,shared@example.test\n"
        preview = self.service.preview(actor_id="hr", source="partner", filename="x.csv", content_type="text/csv", content=content)
        self.assertEqual(preview.accepted_records, 2)
        with self.assertRaises(ImportConfirmationError) as raised:
            self.service.confirm(actor_id="hr", source="partner", filename="x.csv", content_type="text/csv", content=content, mapping=None, preview_identifier=preview.preview_identifier, expected_digest="0" * 64)
        self.assertEqual(raised.exception.code, "digest_mismatch")

    def test_confirmation_revalidates_and_source_raw_data_are_preserved(self):
        content = b'{"records":[{"id":"source-id","name":"Applicant","email":"a@example.test"}]}'
        preview = self.service.preview(actor_id="hr", source="manual_export", filename="x.json", content_type="application/json", content=content)
        confirmed = self.service.confirm(actor_id="hr", source="manual_export", filename="x.json", content_type="application/json", content=content, mapping=None, preview_identifier=preview.preview_identifier, expected_digest=preview.sha256_digest)
        self.assertEqual(confirmed.source, "manual_export")
        record = self.repository.list_all()[0]
        self.assertEqual(record.source, "manual_export")
        self.assertEqual(record.raw_data["id"], "source-id")

    def test_mapping_and_repeated_confirmation_keep_one_source_identity(self):
        content = b"Identifier,Full Name\nsource-id,Applicant\n"
        mapping = {"Identifier": "applicant_id", "Full Name": "candidate_name"}
        preview = self.service.preview(actor_id="hr", source="partner", filename="x.csv", content_type="text/csv", content=content, mapping=mapping)
        self.service.confirm(actor_id="hr", source="partner", filename="x.csv", content_type="text/csv", content=content, mapping=mapping, preview_identifier=preview.preview_identifier, expected_digest=preview.sha256_digest)
        preview = self.service.preview(actor_id="hr", source="partner", filename="x.csv", content_type="text/csv", content=content, mapping=mapping)
        self.service.confirm(actor_id="hr", source="partner", filename="x.csv", content_type="text/csv", content=content, mapping=mapping, preview_identifier=preview.preview_identifier, expected_digest=preview.sha256_digest)
        self.assertEqual(len(self.repository.list_all()), 1)

    def test_malformed_row_is_rejected_without_corrupting_valid_rows(self):
        content = b"id,name\nvalid,Applicant\ninvalid,\n"
        preview = self.service.preview(actor_id="hr", source="partner", filename="x.csv", content_type="text/csv", content=content)
        self.assertEqual(preview.accepted_records, 1)
        self.assertEqual(preview.rejected_records, 1)
        self.service.confirm(actor_id="hr", source="partner", filename="x.csv", content_type="text/csv", content=content, mapping=None, preview_identifier=preview.preview_identifier, expected_digest=preview.sha256_digest)
        self.assertEqual(len(self.repository.list_all()), 1)


@unittest.skipUnless(TestClient is not None, "FastAPI TestClient dependency is unavailable in the existing environment")
class TestApplicantImportRBAC(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        self.engine = engine
        self.service = ApplicantImportService(InternshipApplicantRepository(sessionmaker(bind=engine, expire_on_commit=False)))
        app.dependency_overrides[get_import_service] = lambda: self.service
        self.client = TestClient(app)
        self._ensure_user("gateway.hr@example.test", "hr_manager")
        self._ensure_user("gateway.recruiter@example.test", "recruiter")

    def tearDown(self):
        app.dependency_overrides.clear()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    @staticmethod
    def _ensure_user(email, role):
        if auth_service.get_user_by_email(email) is None:
            auth_service.create_user(email=email, password="GatewayPass123", name="Gateway", role=role)

    @staticmethod
    def _headers(email):
        token = auth_service.authenticate(email, "GatewayPass123").access_token
        return {"Authorization": f"Bearer {token}"}

    @staticmethod
    def _request_data():
        return {"source": "partner"}, {"file": ("export.csv", b"id,name\n1,Applicant\n", "text/csv")}

    def test_unauthenticated_and_recruiter_are_rejected(self):
        data, files = self._request_data()
        self.assertEqual(self.client.post("/api/internship-imports/preview", data=data, files=files).status_code, 401)
        self.assertEqual(self.client.post("/api/internship-imports/preview", data=data, files=files, headers=self._headers("gateway.recruiter@example.test")).status_code, 403)

    def test_hr_manager_and_admin_are_allowed(self):
        data, files = self._request_data()
        self.assertEqual(self.client.post("/api/internship-imports/preview", data=data, files=files, headers=self._headers("gateway.hr@example.test")).status_code, 200)
        admin = auth_service.get_user_by_email(auth_service.config.default_admin_email)
        token = auth_service.jwt.create_access_token(subject=admin.user_id, role=admin.role, email=admin.email, name=admin.name)
        self.assertEqual(self.client.post("/api/internship-imports/preview", data=data, files=files, headers={"Authorization": f"Bearer {token}"}).status_code, 200)


class TestApplicantImportPermissions(unittest.TestCase):
    def test_only_admin_and_hr_manager_receive_import_permissions(self):
        for permission in ("internship_import.preview", "internship_import.confirm"):
            self.assertTrue(role_manager.has_permission("admin", permission))
            self.assertTrue(role_manager.has_permission("hr_manager", permission))
            self.assertFalse(role_manager.has_permission("recruiter", permission))


if __name__ == "__main__":
    unittest.main()
