"""Offline unit tests for excel_export_service (TN2 foundation)."""

from __future__ import annotations

import importlib.util
import io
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
_URL_SPEC = importlib.util.spec_from_file_location(
    "deerflow.tools.builtins.econtract_urls",
    HARNESS_DIR / "deerflow" / "tools" / "builtins" / "econtract_urls.py",
)
_url_mod = importlib.util.module_from_spec(_URL_SPEC)
sys.modules["deerflow.tools.builtins.econtract_urls"] = _url_mod
_URL_SPEC.loader.exec_module(_url_mod)

_MODULE_PATH = HARNESS_DIR / "deerflow" / "tools" / "builtins" / "excel_export_service.py"
_SPEC = importlib.util.spec_from_file_location("excel_export_service", _MODULE_PATH)
ees = importlib.util.module_from_spec(_SPEC)
sys.modules["excel_export_service"] = ees
_SPEC.loader.exec_module(ees)

HAS_OPENPYXL = importlib.util.find_spec("openpyxl") is not None


class TestExcelExportService(unittest.TestCase):
    def test_sanitize_filename(self):
        self.assertEqual(ees.sanitize_filename("../hack/báo cáo 12/2026.xlsx"), "2026.xlsx")
        self.assertEqual(ees.sanitize_filename("bao_cao_thang_12"), "bao_cao_thang_12.xlsx")
        self.assertEqual(ees.sanitize_filename("   "), "bao_cao_thong_ke.xlsx")

    def test_save_temp_and_ttl_cleanup(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir)
            old_file = out_dir / "old_report.xlsx"
            old_file.write_bytes(b"old-data")
            # Backdate mtime by 2 hours
            old_ts = time.time() - 7200
            os.utime(old_file, (old_ts, old_ts))

            saved = ees.save_temp_excel_file(
                filename="fresh_report.xlsx",
                content=b"PK\x03\x04fresh",
                output_dir=out_dir,
                ttl_seconds=3600,
            )
            self.assertFalse(old_file.exists(), "Expired file should be cleaned up")
            self.assertTrue(saved.exists(), "Fresh file should exist")
            self.assertEqual(saved.read_bytes(), b"PK\x03\x04fresh")

    def test_handoff_proxy_mode(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            env = {
                "URL_ECONTRACT_EXCEL_PROXY_PATTERN": "https://econtractdev.mobifone.ai/ai-files/{bot_id}/{thread_id}/{filename}",
            }
            with patch.dict(os.environ, env, clear=False):
                os.environ.pop("URL_ECONTRACT_UPLOAD_EXCEL", None)
                res = ees.handoff_excel_file(
                    filename="bao_cao.xlsx",
                    content=b"PK\x03\x04dummy",
                    output_dir=Path(tmpdir),
                    bot_id="u1",
                    thread_id="t9",
                )
            self.assertEqual(res["mode"], "econtract_proxy")
            self.assertTrue(res["download_url"].startswith("https://econtractdev.mobifone.ai/ai-files/u1/t9/bao_cao_"))
            self.assertTrue(Path(res["local_path"]).exists())

    def test_handoff_upload_mode(self):
        fake_requests = types.ModuleType("requests")
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = '{"data": {"download_url": "https://econtractdev.mobifone.ai/files/abc123"}}'
        mock_resp.json.return_value = {"data": {"download_url": "https://econtractdev.mobifone.ai/files/abc123"}}
        fake_requests.post = MagicMock(return_value=mock_resp)

        with patch.dict(os.environ, {"URL_ECONTRACT_UPLOAD_EXCEL": "http://mock/api/v1/ai-files/upload"}), \
             patch.dict(sys.modules, {"requests": fake_requests}):
            res = ees.handoff_excel_file(
                filename="thong_ke.xlsx",
                content=b"PK\x03\x04dummy",
                token_authorization="secret-jwt",
            )
        self.assertEqual(res["mode"], "econtract_upload")
        self.assertEqual(res["download_url"], "https://econtractdev.mobifone.ai/files/abc123")
        self.assertEqual(
            fake_requests.post.call_args.kwargs["headers"]["Authorization"],
            "Bearer secret-jwt",
        )

    @unittest.skipUnless(HAS_OPENPYXL, "openpyxl not installed in this venv")
    def test_build_contract_status_report_excel_real_workbook(self):
        import openpyxl

        rows = [
            {
                "orgName": "Trung tâm CNTT",
                "processed": 120,
                "processing": 15,
                "prepare_expires": 3,
                "waiting": 5,
                "rejected": 2,
                "canceled": 1,
                "expired": 0,
                "liquidated": 10,
                "total": 153,
            },
            {
                "orgName": "Phòng Big Data",
                "processed": 40,
                "processing": 5,
                "prepare_expires": 1,
                "waiting": 2,
                "rejected": 0,
                "canceled": 0,
                "expired": 0,
                "liquidated": 3,
                "total": 50,
            },
        ]
        filename, content = ees.build_contract_status_report_excel(rows, "01/12/2026", "31/12/2026")
        self.assertTrue(filename.endswith(".xlsx"))
        self.assertTrue(content.startswith(b"PK"))

        wb = openpyxl.load_workbook(io.BytesIO(content))
        ws = wb["ThongKeTrangThai"]
        self.assertEqual(ws["A1"].value, "BÁO CÁO THỐNG KÊ SỐ LƯỢNG HỢP ĐỒNG THEO TRẠNG THÁI")
        self.assertEqual(ws["B4"].value, "Đơn vị / Tổ chức")
        self.assertEqual(ws["A5"].value, "Tổng")
        self.assertEqual(ws["B5"].value, "Trung tâm CNTT")
        self.assertEqual(ws["K5"].value, 153)
        self.assertEqual(ws["A6"].value, 1)
        self.assertEqual(ws["B6"].value, "Phòng Big Data")

    @unittest.skipUnless(HAS_OPENPYXL, "openpyxl not installed in this venv")
    def test_build_contract_list_excel_real_workbook(self):
        import openpyxl

        contracts = [
            {
                "name": "Hợp đồng cung cấp dịch vụ A",
                "contract_no": "HD-2026-001",
                "status": 20,
                "created_at": "2026-12-10",
                "sign_time": "2026-12-25",
                "name_user_create": "Nguyễn Văn A",
                "contract_uid": "UID-001",
            },
            {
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
        wb = openpyxl.load_workbook(io.BytesIO(content))
        ws = wb["DanhSachHopDong"]
        self.assertEqual(ws["D5"].value, "Đang xử lý")
        self.assertEqual(ws["D6"].value, "Đã ký hoàn thành")


if __name__ == "__main__":
    unittest.main()
