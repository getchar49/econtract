"""Offline unit tests for paginated contract fetchers and export_statistical_report_excel."""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

HARNESS_DIR = Path(__file__).resolve().parents[1] / "packages" / "harness"
if str(HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(HARNESS_DIR))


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
csr = _load_builtin("contract_status_report_tool")
sci = _load_builtin("search_contract_information_tool")
_load_builtin("excel_export_service")
eet = _load_builtin("excel_export_tool")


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

    def test_export_status_summary_proxy_mode(self):
        chunk_resp = _mock_resp(
            200,
            [
                {"orgName": "TT CNTT", "processed": 10, "processing": 2, "total": 12},
                {"orgName": "Big Data", "processed": 4, "processing": 1, "total": 5},
            ],
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            env = {
                "URL_CONTRACT_STATUS_REPORT": "http://mock/report",
                "EXCEL_EXPORT_DIR": tmpdir,
                "URL_ECONTRACT_EXCEL_PROXY_PATTERN": "https://econtractdev.mobifone.ai/ai-files/{bot_id}/{thread_id}/{filename}",
            }
            with patch.dict(os.environ, env, clear=False), \
                 patch.object(csr.requests, "get", return_value=chunk_resp):
                os.environ.pop("URL_ECONTRACT_UPLOAD_EXCEL", None)
                out = eet._export_statistical_report_excel(
                    report_type="status_summary",
                    token_authorization="tok",
                    org_id=10,
                    bot_id="b1",
                    thread_id="t1",
                    start_date="01/12/2026",
                    end_date="31/12/2026",
                )

            self.assertIn("Đã xuất file Excel thành công", out)
            self.assertIn("https://econtractdev.mobifone.ai/ai-files/b1/t1/bao_cao_thong_ke_hop_dong_", out)
            xlsx_files = list(Path(tmpdir).glob("*.xlsx"))
            self.assertEqual(len(xlsx_files), 1)
            self.assertTrue(xlsx_files[0].read_bytes().startswith(b"PK"))

    def test_export_received_contracts_local_temp_mode(self):
        recv_resp = _mock_resp(
            200,
            {
                "entities": [
                    {
                        "name": "Người ký A",
                        "status": 20,
                        "participant": {
                            "contract": {
                                "name": "HĐ Nhận 1",
                                "contract_no": "REC-01",
                                "status": 20,
                                "created_at": "2026-12-15",
                                "contract_uid": "UID-R1",
                            }
                        },
                    }
                ],
                "total_elements": 1,
                "total_pages": 1,
            },
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            env = {
                "URL_GET_CONTRACT_RECIEVED": "http://mock/received",
                "EXCEL_EXPORT_DIR": tmpdir,
            }
            with patch.dict(os.environ, env, clear=False), \
                 patch.object(sci.requests, "get", return_value=recv_resp):
                os.environ.pop("URL_ECONTRACT_UPLOAD_EXCEL", None)
                os.environ.pop("URL_ECONTRACT_EXCEL_PROXY_PATTERN", None)
                out = eet._export_statistical_report_excel(
                    report_type="received_contracts",
                    token_authorization="tok",
                    org_id=10,
                    start_date="01/12/2026",
                    end_date="31/12/2026",
                )

            self.assertIn("Đã tạo file Excel thành công ở chế độ nội bộ", out)
            self.assertEqual(len(list(Path(tmpdir).glob("*.xlsx"))), 1)


if __name__ == "__main__":
    unittest.main()
