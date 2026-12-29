"""Offline unit tests for export_statistical_report_excel (YC2) and reports download router."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
HARNESS_DIR = BACKEND_DIR / "packages" / "harness"
for _p in (str(HARNESS_DIR), str(BACKEND_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _ensure_stub_deps() -> None:
    if "requests" not in sys.modules:
        try:
            import requests  # noqa: F401
        except ImportError:
            req_mod = types.ModuleType("requests")

            class RequestException(Exception):
                pass

            req_mod.RequestException = RequestException
            req_mod.get = MagicMock()
            req_mod.post = MagicMock()
            sys.modules["requests"] = req_mod

    if "langchain.tools" not in sys.modules:
        try:
            import langchain.tools  # noqa: F401
        except ImportError:
            lc_mod = types.ModuleType("langchain")
            lc_tools = types.ModuleType("langchain.tools")

            class _GenericStub:
                def __class_getitem__(cls, _item):
                    return cls

            def _tool_decorator(*_args, **_kwargs):
                def _wrap(fn):
                    return fn
                return _wrap

            lc_tools.ToolRuntime = _GenericStub
            lc_tools.tool = _tool_decorator
            sys.modules["langchain"] = lc_mod
            sys.modules["langchain.tools"] = lc_tools

    if "langgraph.typing" not in sys.modules:
        try:
            import langgraph.typing  # noqa: F401
        except ImportError:
            lg_mod = types.ModuleType("langgraph")
            lg_typing = types.ModuleType("langgraph.typing")
            lg_typing.ContextT = object
            sys.modules["langgraph"] = lg_mod
            sys.modules["langgraph.typing"] = lg_typing

    if "deerflow.agents.thread_state" not in sys.modules:
        df_pkg = sys.modules.setdefault("deerflow", types.ModuleType("deerflow"))
        df_pkg.__path__ = [str(HARNESS_DIR / "deerflow")]
        df_tools = sys.modules.setdefault("deerflow.tools", types.ModuleType("deerflow.tools"))
        df_tools.__path__ = [str(HARNESS_DIR / "deerflow" / "tools")]
        df_builtins = sys.modules.setdefault("deerflow.tools.builtins", types.ModuleType("deerflow.tools.builtins"))
        df_builtins.__path__ = [str(HARNESS_DIR / "deerflow" / "tools" / "builtins")]
        df_agents = types.ModuleType("deerflow.agents")
        df_ts = types.ModuleType("deerflow.agents.thread_state")
        df_ts.ThreadState = dict
        sys.modules["deerflow.agents"] = df_agents
        sys.modules["deerflow.agents.thread_state"] = df_ts


_ensure_stub_deps()


def _load_builtin(name: str):
    mod_name = f"deerflow.tools.builtins.{name}"
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    path = HARNESS_DIR / "deerflow" / "tools" / "builtins" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_load_builtin("econtract_urls")
sci = _load_builtin("search_contract_information_tool")
ees = _load_builtin("excel_export_service")
eet = _load_builtin("excel_export_tool")

HAS_FASTAPI = importlib.util.find_spec("fastapi") is not None


def _mock_resp(status_code: int = 200, json_data=None, text: str = "{}") -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.json.return_value = json_data
    return resp


class TestExcelExportTool(unittest.TestCase):
    def test_fetch_all_created_contracts_paginates_and_respects_cap(self):
        page0 = _mock_resp(
            200,
            {
                "entities": [{"name": f"HD-{i}", "status": 20} for i in range(3)],
                "total_elements": 5,
                "total_pages": 2,
            },
        )
        page1 = _mock_resp(
            200,
            {
                "entities": [{"name": f"HD-{i}", "status": 30} for i in range(3, 5)],
                "total_elements": 5,
                "total_pages": 2,
            },
        )
        with patch.dict(os.environ, {"URL_GET_CONTRACT_CREATED": "http://mock/created"}), \
             patch.object(sci.requests, "get", side_effect=[page0, page1]) as mock_get:
            items, total, err = sci.fetch_all_created_contracts("tok", page_size=3, max_records=10)

        self.assertIsNone(err)
        self.assertEqual(total, 5)
        self.assertEqual(len(items), 5)
        self.assertEqual(mock_get.call_count, 2)

    def test_rp_by_status_within_31_days_emits_exact_4_filter_keys(self):
        sse_action = {}
        out = eet._export_statistical_report_excel(
            report_type="status_summary",
            token_authorization="tok",
            org_id="12",
            start_date="01/12/2026",
            end_date="31/12/2026",
            fetch_child_data=True,
            text_search="  Mobifone  ",
            configurable={"_sse_action": sse_action},
        )

        self.assertIn("Bạn có thể tải báo cáo trạng thái hợp đồng", out)
        self.assertNotIn("http://", out)
        self.assertNotIn("https://", out)
        self.assertEqual(
            sse_action["excel"],
            {
                "code": "rp-by-status",
                "orgId": 12,
                "filters": {
                    "from_date": "2026-12-01",
                    "to_date": "2026-12-31",
                    "fetchChildData": True,
                    "textSearch": "Mobifone",
                },
            },
        )
        self.assertEqual(
            set(sse_action["excel"]["filters"].keys()),
            {"from_date", "to_date", "fetchChildData", "textSearch"},
        )

    def test_rp_by_status_over_31_days_reminds_without_excel_payload(self):
        sse_action = {}
        out = eet._export_statistical_report_excel(
            report_type="rp-by-status",
            token_authorization="tok",
            org_id=12,
            start_date="2026-11-01",
            end_date="2026-12-31",
            configurable={"_sse_action": sse_action},
        )

        self.assertIn("tối đa 31 ngày", out)
        self.assertNotIn("excel", sse_action)

    def test_export_contract_list_creates_file_and_emits_file_id_only(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sse_action = {}
            fake_identity = ees.VerifiedCaller(user_id=77, org_id=88)
            fake_entities = [
                {
                    "contract_id": 501,
                    "name": "HĐ Nhận 1",
                    "contract_no": "REC-01",
                    "status": 20,
                    "created_at": "2026-12-15",
                    "contract_uid": "UID-R1",
                }
            ]
            with patch.dict(os.environ, {"EXCEL_EXPORT_DIR": tmpdir}), \
                 patch.object(eet, "verify_econtract_token", return_value=fake_identity), \
                 patch.object(eet, "fetch_ai_agent_contracts", return_value=(fake_entities, 1)):
                out = eet._export_statistical_report_excel(
                    report_type="received_contracts",
                    token_authorization="tok-secret",
                    start_date="01/12/2026",
                    end_date="31/12/2026",
                    configurable={"_sse_action": sse_action},
                )

            self.assertNotIn("tok-secret", out)
            self.assertNotIn("http://", out)
            self.assertNotIn("https://", out)
            self.assertIn("excel", sse_action)
            self.assertEqual(list(sse_action["excel"].keys()), ["fileId"])
            file_id = sse_action["excel"]["fileId"]
            self.assertRegex(file_id, ees.FILE_ID_PATTERN)
            xlsx_path = Path(tmpdir) / f"{file_id}.xlsx"
            meta_path = Path(tmpdir) / f"{file_id}.meta.json"
            self.assertTrue(xlsx_path.exists())
            self.assertTrue(xlsx_path.read_bytes().startswith(b"PK"))
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self.assertEqual(meta["owner_user_id"], 77)
            self.assertEqual(meta["owner_org_id"], 88)
            self.assertEqual(meta["contract_ids"], ["501"])
            self.assertNotIn("tok-secret", meta_path.read_text(encoding="utf-8"))

    @unittest.skipUnless(HAS_FASTAPI, "fastapi not installed in this venv")
    def test_reports_router_headers_and_error_response(self):
        from app.gateway.routers import reports

        headers = {
            "X-Report-User-Id": "123",
            "X-Report-Org-Id": "456",
            "X-Report-Authorized": "true",
            "X-Report-Expires-At": "1767001800000",
        }
        with patch.object(reports, "serve_report_file", return_value=(b"PK\x03\x04ok", headers)):
            resp = reports.download_report_file("rpt_abc123", authorization="Bearer tok")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.media_type, ees.XLSX_CONTENT_TYPE)
        self.assertEqual(resp.headers["content-type"], ees.XLSX_CONTENT_TYPE)
        self.assertEqual(resp.headers["x-report-user-id"], "123")
        self.assertEqual(resp.headers["x-report-org-id"], "456")
        self.assertEqual(resp.headers["x-report-authorized"], "true")
        self.assertEqual(resp.headers["x-report-expires-at"], "1767001800000")

        with patch.object(reports, "serve_report_file", side_effect=ees.ReportFileError(403, "Forbidden")):
            err_resp = reports.download_report_file("rpt_abc123", authorization="Bearer tok")
        self.assertEqual(err_resp.status_code, 403)
        self.assertEqual(err_resp.headers["cache-control"], "no-store")
        self.assertEqual(json.loads(err_resp.body.decode("utf-8")), {"detail": "Forbidden"})


if __name__ == "__main__":
    unittest.main()
