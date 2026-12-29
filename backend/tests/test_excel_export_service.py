"""Offline unit tests for excel_export_service (YC2)."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

HARNESS_DIR = Path(__file__).resolve().parents[1] / "packages" / "harness"
_df_pkg = sys.modules.setdefault("deerflow", types.ModuleType("deerflow"))
_df_pkg.__path__ = [str(HARNESS_DIR / "deerflow")]
_df_tools = sys.modules.setdefault("deerflow.tools", types.ModuleType("deerflow.tools"))
_df_tools.__path__ = [str(HARNESS_DIR / "deerflow" / "tools")]
_df_builtins = sys.modules.setdefault("deerflow.tools.builtins", types.ModuleType("deerflow.tools.builtins"))
_df_builtins.__path__ = [str(HARNESS_DIR / "deerflow" / "tools" / "builtins")]

if "requests" not in sys.modules:
    try:
        import requests  # noqa: F401
    except ImportError:
        _req = types.ModuleType("requests")

        class RequestException(Exception):
            pass

        _req.RequestException = RequestException
        _req.post = MagicMock()
        sys.modules["requests"] = _req

_URL_SPEC = importlib.util.spec_from_file_location(
    "deerflow.tools.builtins.econtract_urls",
    HARNESS_DIR / "deerflow" / "tools" / "builtins" / "econtract_urls.py",
)
_url_mod = importlib.util.module_from_spec(_URL_SPEC)
sys.modules["deerflow.tools.builtins.econtract_urls"] = _url_mod
_URL_SPEC.loader.exec_module(_url_mod)

_MODULE_PATH = HARNESS_DIR / "deerflow" / "tools" / "builtins" / "excel_export_service.py"
_SPEC = importlib.util.spec_from_file_location("deerflow.tools.builtins.excel_export_service", _MODULE_PATH)
ees = importlib.util.module_from_spec(_SPEC)
sys.modules["deerflow.tools.builtins.excel_export_service"] = ees
_SPEC.loader.exec_module(ees)

HAS_OPENPYXL = importlib.util.find_spec("openpyxl") is not None


def _mock_resp(status_code: int = 200, json_data=None, text: str = "{}") -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    if json_data is None:
        resp.json.side_effect = ValueError("No JSON")
    else:
        resp.json.return_value = json_data
    return resp


class TestExcelExportService(unittest.TestCase):
    def test_verify_econtract_token_success_and_strips_bearer(self):
        resp = _mock_resp(
            200,
            {"success": True, "type": 0, "customer": {"id": 123, "organization_id": 456}},
        )
        with patch.dict(os.environ, {"URL_VERIFY_TOKEN": "http://mock/api/v1/token"}), \
             patch.object(ees.requests, "post", return_value=resp) as mock_post:
            identity = ees.verify_econtract_token("Bearer raw-jwt-token")

        self.assertEqual(identity.user_id, 123)
        self.assertEqual(identity.org_id, 456)
        self.assertEqual(mock_post.call_args.kwargs["json"], {"access_token": "raw-jwt-token"})

    def test_verify_econtract_token_rejects_invalid_or_wrong_type(self):
        env = {"URL_VERIFY_TOKEN": "http://mock/api/v1/token"}
        with patch.dict(os.environ, env):
            with patch.object(ees.requests, "post", return_value=_mock_resp(401, {"success": False})):
                with self.assertRaises(ees.ReportFileError) as ctx:
                    ees.verify_econtract_token("expired-jwt")
                self.assertEqual(ctx.exception.status_code, 401)

            with patch.object(
                ees.requests,
                "post",
                return_value=_mock_resp(200, {"success": True, "type": 1, "customer": {"id": 1, "organization_id": 2}}),
            ):
                with self.assertRaises(ees.ReportFileError) as ctx:
                    ees.verify_econtract_token("wrong-type-jwt")
                self.assertEqual(ctx.exception.status_code, 401)

            with patch.object(ees.requests, "post", return_value=_mock_resp(502, {})):
                with self.assertRaises(ees.ReportFileError) as ctx:
                    ees.verify_econtract_token("tok")
                self.assertEqual(ctx.exception.status_code, 503)

    def test_fetch_ai_agent_contracts_paginates_and_handles_all_limit(self):
        env = {"URL_AI_AGENT_CONTRACT_SEARCH": "http://mock/api/v1/contracts/ai-agent/contracts/search"}
        page0 = _mock_resp(
            200,
            {"total_pages": 2, "total_elements": 3, "entities": [{"contract_id": 10}, {"contract_id": 11}]},
        )
        page1 = _mock_resp(
            200,
            {"total_pages": 2, "total_elements": 3, "entities": [{"contract_id": 12}]},
        )
        with patch.dict(os.environ, env), \
             patch.object(ees.requests, "post", side_effect=[page0, page1]) as mock_post:
            items, total = ees.fetch_ai_agent_contracts(
                token_authorization="tok",
                source="CREATED",
                max_records=10,
            )
        self.assertEqual(total, 3)
        self.assertEqual([x["contract_id"] for x in items], [10, 11, 12])
        self.assertEqual(mock_post.call_count, 2)

        with patch.dict(os.environ, env), \
             patch.object(ees.requests, "post", return_value=_mock_resp(400, {"message": "exceeded 100"})):
            with self.assertRaises(ees.ReportFileError) as ctx:
                ees.fetch_ai_agent_contracts(token_authorization="tok", source="ALL")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("100 bản ghi", ctx.exception.detail)

    def test_save_and_serve_report_file_full_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir)
            xlsx_bytes = b"PK\x03\x04fake-xlsx-content"
            fixed_now = 1_767_000_000_000
            stored = ees.save_report_file(
                filename="danh_sach.xlsx",
                content=xlsx_bytes,
                owner_user_id=123,
                owner_org_id=456,
                source_query={"source": "CREATED", "from_date": "2026-12-01", "to_date": "2026-12-31"},
                contract_ids=["101", "102"],
                output_dir=out_dir,
                now_ms=fixed_now,
            )
            self.assertRegex(stored.file_id, ees.FILE_ID_PATTERN)
            self.assertEqual(stored.expires_at_ms - fixed_now, ees.MAX_TTL_MS)

            identity_ok = ees.VerifiedCaller(user_id=123, org_id=456)
            entities_ok = [{"contract_id": 101}, {"contract_id": 102}, {"contract_id": 103}]

            # First and second download: exact headers & fixed X-Report-Expires-At (never extended)
            with patch.object(ees, "verify_econtract_token", return_value=identity_ok), \
                 patch.object(ees, "fetch_ai_agent_contracts", return_value=(entities_ok, 3)):
                b1, h1 = ees.serve_report_file(
                    file_id=stored.file_id,
                    authorization_header="Bearer tok-ok",
                    output_dir=out_dir,
                    now_ms=fixed_now + 10_000,
                )
                b2, h2 = ees.serve_report_file(
                    file_id=stored.file_id,
                    authorization_header="Bearer tok-ok",
                    output_dir=out_dir,
                    now_ms=fixed_now + 60_000,
                )

            self.assertEqual(b1, xlsx_bytes)
            self.assertEqual(b2, xlsx_bytes)
            self.assertEqual(h1["X-Report-User-Id"], "123")
            self.assertEqual(h1["X-Report-Org-Id"], "456")
            self.assertEqual(h1["X-Report-Authorized"], "true")
            self.assertEqual(h1["X-Report-Expires-At"], str(stored.expires_at_ms))
            self.assertEqual(h1["X-Report-Expires-At"], h2["X-Report-Expires-At"])

            # 401 missing/invalid token, followed by 403 wrong user (no bleed)
            with self.assertRaises(ees.ReportFileError) as ctx_no_auth:
                ees.serve_report_file(
                    file_id=stored.file_id,
                    authorization_header="",
                    output_dir=out_dir,
                    now_ms=fixed_now + 10_000,
                )
            self.assertEqual(ctx_no_auth.exception.status_code, 401)

            with patch.object(ees, "verify_econtract_token", return_value=ees.VerifiedCaller(user_id=999, org_id=456)):
                with self.assertRaises(ees.ReportFileError) as ctx_user:
                    ees.serve_report_file(
                        file_id=stored.file_id,
                        authorization_header="Bearer tok-other-user",
                        output_dir=out_dir,
                        now_ms=fixed_now + 10_000,
                    )
                self.assertEqual(ctx_user.exception.status_code, 403)

            # 403 wrong org
            with patch.object(ees, "verify_econtract_token", return_value=ees.VerifiedCaller(user_id=123, org_id=999)):
                with self.assertRaises(ees.ReportFileError) as ctx_org:
                    ees.serve_report_file(
                        file_id=stored.file_id,
                        authorization_header="Bearer tok-other-org",
                        output_dir=out_dir,
                        now_ms=fixed_now + 10_000,
                    )
                self.assertEqual(ctx_org.exception.status_code, 403)

            # 403 partial revocation (contract 102 no longer accessible)
            with patch.object(ees, "verify_econtract_token", return_value=identity_ok), \
                 patch.object(ees, "fetch_ai_agent_contracts", return_value=([{"contract_id": 101}], 1)):
                with self.assertRaises(ees.ReportFileError) as ctx_revoked:
                    ees.serve_report_file(
                        file_id=stored.file_id,
                        authorization_header="Bearer tok-ok",
                        output_dir=out_dir,
                        now_ms=fixed_now + 10_000,
                    )
                self.assertEqual(ctx_revoked.exception.status_code, 403)

            # 404 invalid fileId and missing fileId
            with self.assertRaises(ees.ReportFileError) as ctx_bad_id:
                ees.serve_report_file(
                    file_id="../escape",
                    authorization_header="Bearer tok-ok",
                    output_dir=out_dir,
                )
            self.assertEqual(ctx_bad_id.exception.status_code, 404)

            with patch.object(ees, "verify_econtract_token", return_value=identity_ok):
                with self.assertRaises(ees.ReportFileError) as ctx_missing:
                    ees.serve_report_file(
                        file_id="nonexistent_file_123",
                        authorization_header="Bearer tok-ok",
                        output_dir=out_dir,
                    )
                self.assertEqual(ctx_missing.exception.status_code, 404)

            # 410 expired file + auto cleanup
            with patch.object(ees, "verify_econtract_token", return_value=identity_ok):
                with self.assertRaises(ees.ReportFileError) as ctx_expired:
                    ees.serve_report_file(
                        file_id=stored.file_id,
                        authorization_header="Bearer tok-ok",
                        output_dir=out_dir,
                        now_ms=stored.expires_at_ms + 1,
                    )
                self.assertEqual(ctx_expired.exception.status_code, 410)
            self.assertFalse((out_dir / f"{stored.file_id}.xlsx").exists())
            self.assertFalse((out_dir / f"{stored.file_id}.meta.json").exists())

    def test_save_report_file_rejects_oversized_xlsx(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(ees.ReportFileError) as ctx:
                ees.save_report_file(
                    filename="huge.xlsx",
                    content=b"0" * (ees.MAX_XLSX_BYTES + 1),
                    owner_user_id=1,
                    owner_org_id=2,
                    source_query={"source": "CREATED"},
                    contract_ids=["1"],
                    output_dir=Path(tmpdir),
                )
            self.assertEqual(ctx.exception.status_code, 400)

    @unittest.skipUnless(HAS_OPENPYXL, "openpyxl not installed in this venv")
    def test_build_contract_list_excel_real_workbook(self):
        import openpyxl

        contracts = [
            {
                "contract_id": 101,
                "name": "Hợp đồng cung cấp dịch vụ A",
                "contract_no": "HD-2026-001",
                "status": 20,
                "created_at": "2026-12-10",
                "sign_time": "2026-12-25",
                "name_user_create": "Nguyễn Văn A",
                "contract_uid": "UID-001",
            },
            {
                "contract_id": 102,
                "name": "Hợp đồng bảo trì B",
                "contract_no": "HD-2026-002",
                "status": 30,
                "created_at": "2026-12-12",
                "sign_time": "2026-12-20",
                "name_user_create": "Trần Thị B",
                "contract_uid": "UID-002",
            },
        ]
        filename, content = ees.build_contract_list_excel(
            contracts,
            status_mapping={20: "Đang xử lý", 30: "Đã ký hoàn thành"},
        )
        self.assertTrue(filename.endswith(".xlsx"))
        self.assertTrue(content.startswith(b"PK"))
        wb = openpyxl.load_workbook(io.BytesIO(content))
        ws = wb["DanhSachHopDong"]
        self.assertEqual(ws["D5"].value, "Đang xử lý")
        self.assertEqual(ws["D6"].value, "Đã ký hoàn thành")


if __name__ == "__main__":
    unittest.main()
