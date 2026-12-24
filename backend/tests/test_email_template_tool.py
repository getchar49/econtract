"""Offline unit tests for email_template_tool (TN1).

Runs with either `pytest` (in CI/container) or directly with Python's built-in
`unittest` inside a minimal local `.venv` without needing langchain/langgraph/requests
installed globally.
"""

from __future__ import annotations

import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure harness package is importable when running from repo root
HARNESS_DIR = Path(__file__).resolve().parents[1] / "packages" / "harness"
if str(HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(HARNESS_DIR))


def _ensure_stub_deps() -> None:
    """Provide lightweight stubs when running in a minimal local venv without LangChain."""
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
            req_mod.put = MagicMock()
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
        try:
            import deerflow.agents.thread_state  # noqa: F401
        except ImportError:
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

try:
    from deerflow.tools.builtins import email_template_tool as ett  # noqa: E402
except ImportError:
    import importlib.util

    _module_path = HARNESS_DIR / "deerflow" / "tools" / "builtins" / "email_template_tool.py"
    _spec = importlib.util.spec_from_file_location("email_template_tool", _module_path)
    ett = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(ett)

SAMPLE_HTML = """
<table>
  <tr>
    <td>
      <p>Kính gửi&nbsp;<b>#RECEIVERNAME#</b>,</p>
      <p>Hệ thống eContract thông báo hợp đồng <span>#CONTRACTNAME#</span> đang chờ xử lý.</p>
      <p>Trân trọng cảm ơn &amp; chúc thành công!</p>
    </td>
  </tr>
</table>
""".strip()


def _mock_response(status_code: int = 200, json_data=None, text: str = "") -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text or ""
    if json_data is None:
        resp.json.side_effect = ValueError("No JSON body")
    else:
        resp.json.return_value = json_data
    return resp


class TestEmailTemplateTool(unittest.TestCase):
    def test_build_email_template_detail_url(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("URL_EMAIL_TEMPLATE_WEB_DETAIL", None)
            self.assertEqual(ett._build_email_template_detail_url("52"), "")

        with patch.dict(
            os.environ,
            {"URL_EMAIL_TEMPLATE_WEB_DETAIL": "https://econtractdev.mobifone.ai/main/email-template/detail/{id}"},
        ):
            self.assertEqual(
                ett._build_email_template_detail_url(52),
                "https://econtractdev.mobifone.ai/main/email-template/detail/52",
            )
            self.assertEqual(ett._build_email_template_detail_url(""), "")

        with patch.dict(
            os.environ,
            {"URL_EMAIL_TEMPLATE_WEB_DETAIL": "https://econtractdev.mobifone.ai/main/email-template/detail/"},
        ):
            self.assertEqual(
                ett._build_email_template_detail_url("108"),
                "https://econtractdev.mobifone.ai/main/email-template/detail/108",
            )

    def test_extract_readable_text_unescapes_entities(self):
        preview = ett._extract_readable_text_from_html(SAMPLE_HTML)
        self.assertIn("Kính gửi #RECEIVERNAME# ,", preview)
        self.assertIn("Trân trọng cảm ơn & chúc thành công!", preview)
        self.assertNotIn("&nbsp;", preview)
        self.assertNotIn("&amp;", preview)

    def test_apply_text_edits_handles_nbsp_inline_tags_and_multi_edits(self):
        updated, applied, failed = ett._apply_text_edits_to_html(
            base_html=SAMPLE_HTML,
            edits=[
                {"old_text": "Kính gửi #RECEIVERNAME#", "new_text": "Thân gửi #RECEIVERNAME#"},
                {"old_text": "hợp đồng #CONTRACTNAME# đang chờ xử lý", "new_text": "tài liệu #CONTRACTNAME# cần ký gấp"},
                {"old_text": "Trân trọng cảm ơn & chúc thành công!", "new_text": "Xin chân thành cảm ơn!"},
            ],
        )
        self.assertEqual(applied, 3)
        self.assertEqual(failed, [])
        self.assertIn("<table>", updated)
        self.assertIn("</table>", updated)
        self.assertIn("Thân gửi #RECEIVERNAME#", updated)
        self.assertIn("tài liệu #CONTRACTNAME# cần ký gấp", updated)
        self.assertIn("Xin chân thành cảm ơn!", updated)

    def test_apply_text_edits_reports_unmatched_text(self):
        updated, applied, failed = ett._apply_text_edits_to_html(
            base_html=SAMPLE_HTML,
            old_text="Câu này hoàn toàn không tồn tại",
            new_text="Nội dung mới",
        )
        self.assertEqual(applied, 0)
        self.assertEqual(failed, ["Câu này hoàn toàn không tồn tại"])
        self.assertEqual(updated, SAMPLE_HTML)

    def test_create_org_email_template_fallbacks_to_list_for_id_and_includes_link(self):
        env = {
            "URL_CREATE_ORG_EMAIL_TEMPLATE": "http://mock/create-org-message",
            "URL_LIST_ORG_EMAIL_TEMPLATES": "http://mock/list-org-message",
            "URL_GET_BASE_EMAIL_TEMPLATES": "http://mock/get-template-email",
            "URL_EMAIL_TEMPLATE_WEB_DETAIL": "https://econtractdev.mobifone.ai/main/email-template/detail/{id}",
        }
        base_tpl = {
            "id": 9,
            "code": "contract_sign_config",
            "codeName": "Yêu cầu ký hợp đồng",
            "name": "[Ký] #CONTRACTNAME#",
            "mailTemplate": SAMPLE_HTML,
            "type": 1,
        }
        # First list-org-message returns empty (not yet created), second returns newly created id=205
        list_calls = [
            _mock_response(200, []),
            _mock_response(200, [{"id": 205, "code": "contract_sign_config", "name": "[Ký gấp] #CONTRACTNAME#"}]),
        ]
        base_resp = _mock_response(200, [base_tpl])
        post_resp = _mock_response(200, {})  # API returned empty JSON without id

        def fake_get(url, **_kwargs):
            if "list-org-message" in url:
                return list_calls.pop(0)
            return base_resp

        with patch.dict(os.environ, env), \
             patch.object(ett.requests, "get", side_effect=fake_get), \
             patch.object(ett.requests, "post", return_value=post_resp) as mock_post:
            res = ett._create_org_email_template(
                token="tok",
                code="contract_sign_config",
                name="[Ký gấp] #CONTRACTNAME#",
                old_text="Kính gửi #RECEIVERNAME#",
                new_text="Chào #RECEIVERNAME#",
            )

        self.assertIn("Đã tạo mẫu email thành công", res)
        self.assertIn("Mã định danh (ID): 205", res)
        self.assertIn("https://econtractdev.mobifone.ai/main/email-template/detail/205", res)
        sent_body = mock_post.call_args.kwargs["json"]
        self.assertIn("<table>", sent_body["mailTemplate"])
        self.assertIn("Chào #RECEIVERNAME#", sent_body["mailTemplate"])

    def test_update_org_email_template_rejects_unmatched_edit_without_calling_put(self):
        env = {
            "URL_UPDATE_ORG_EMAIL_TEMPLATE": "http://mock/update-org-message",
            "URL_ORG_EMAIL_TEMPLATE_DETAIL": "http://mock/org-message",
        }
        detail_resp = _mock_response(
            200,
            {"id": 52, "code": "contract_transfer_config", "name": "Tiêu đề cũ", "mailTemplate": SAMPLE_HTML},
        )

        with patch.dict(os.environ, env), \
             patch.object(ett.requests, "get", return_value=detail_resp), \
             patch.object(ett.requests, "put") as mock_put:
            res = ett._update_org_email_template(
                token="tok",
                template_id="52",
                name="Tiêu đề cũ",
                old_text="Đoạn không có trong email",
                new_text="Đoạn mới",
            )

        self.assertIn("CHƯA lưu thay đổi", res)
        mock_put.assert_not_called()

    def test_update_org_email_template_success_includes_id_and_link(self):
        env = {
            "URL_UPDATE_ORG_EMAIL_TEMPLATE": "http://mock/update-org-message",
            "URL_ORG_EMAIL_TEMPLATE_DETAIL": "http://mock/org-message",
            "URL_EMAIL_TEMPLATE_WEB_DETAIL": "https://econtractdev.mobifone.ai/main/email-template/detail/{id}",
        }
        detail_resp = _mock_response(
            200,
            {"id": 52, "code": "contract_transfer_config", "name": "Tiêu đề cũ", "mailTemplate": SAMPLE_HTML},
        )
        put_resp = _mock_response(200, {"status": 200})

        with patch.dict(os.environ, env), \
             patch.object(ett.requests, "get", return_value=detail_resp), \
             patch.object(ett.requests, "put", return_value=put_resp) as mock_put:
            res = ett._update_org_email_template(
                token="tok",
                template_id="52",
                name="Tiêu đề mới",
                edits=[{"old_text": "Trân trọng cảm ơn & chúc thành công!", "new_text": "Cảm ơn Quý khách!"}],
            )

        self.assertIn("Đã cập nhật mẫu email thành công", res)
        self.assertIn("Mã định danh (ID): 52", res)
        self.assertIn("https://econtractdev.mobifone.ai/main/email-template/detail/52", res)
        sent_body = mock_put.call_args.kwargs["json"]
        self.assertIn("<table>", sent_body["mailTemplate"])
        self.assertIn("Cảm ơn Quý khách!", sent_body["mailTemplate"])

    def test_list_and_detail_include_id_and_link(self):
        env = {
            "URL_LIST_ORG_EMAIL_TEMPLATES": "http://mock/list-org-message",
            "URL_ORG_EMAIL_TEMPLATE_DETAIL": "http://mock/org-message",
            "URL_EMAIL_TEMPLATE_WEB_DETAIL": "https://econtractdev.mobifone.ai/main/email-template/detail/{id}",
        }
        list_resp = _mock_response(
            200,
            [{"id": 108, "code": "review", "codeName": "Yêu cầu xem xét hợp đồng", "name": "Xem xét"}],
        )
        detail_resp = _mock_response(
            200,
            {"id": 108, "code": "review", "codeName": "Yêu cầu xem xét hợp đồng", "name": "Xem xét", "mailTemplate": SAMPLE_HTML, "templateVariables": {"CONTRACTNAME": "Tên HĐ"}},
        )

        with patch.dict(os.environ, env), patch.object(ett.requests, "get", return_value=list_resp):
            list_out = ett._fetch_org_email_templates("tok")
        self.assertIn("(ID: 108)", list_out)
        self.assertIn("[Xem mẫu](https://econtractdev.mobifone.ai/main/email-template/detail/108)", list_out)

        with patch.dict(os.environ, env), patch.object(ett.requests, "get", return_value=detail_resp):
            detail_out = ett._fetch_org_email_template_detail("tok", "108")
        self.assertIn("Mã định danh ID: 108", detail_out)
        self.assertIn("[Xem chi tiết mẫu email](https://econtractdev.mobifone.ai/main/email-template/detail/108)", detail_out)

    def test_detail_recovers_base_table_html_consistently_with_update(self):
        env = {
            "URL_ORG_EMAIL_TEMPLATE_DETAIL": "http://mock/org-message",
            "URL_GET_BASE_EMAIL_TEMPLATES": "http://mock/get-template-email",
        }
        broken_plain_org = {
            "id": 116,
            "code": "contract_expire_config",
            "messageId": 45,
            "name": "[TEST] Expired",
            "mailTemplate": "Xin chào bạn/Dear:\nBA Mã hợp đồng: #CONTRACTUID#",
        }
        base_tpl = {
            "id": 45,
            "code": "contract_expire_config",
            "codeName": "Thông báo hợp đồng đã quá hạn",
            "mailTemplate": SAMPLE_HTML,
            "templateVariables": {"CONTRACTNAME": "Tên HĐ"},
        }

        def fake_get(url, **_kwargs):
            if "org-message" in url:
                return _mock_response(200, broken_plain_org)
            return _mock_response(200, [base_tpl])

        with patch.dict(os.environ, env), patch.object(ett.requests, "get", side_effect=fake_get):
            detail_out = ett._fetch_org_email_template_detail("tok", "116")

        self.assertIn("Hệ thống eContract thông báo hợp đồng", detail_out)
        self.assertNotIn("BA Mã hợp đồng", detail_out)

    def test_post_action_guidance_suppresses_click_instruction_without_url(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("URL_EMAIL_TEMPLATE_WEB_DETAIL", None)
            no_url_msg = ett._format_post_action_guidance("116", "cập nhật")
            self.assertIn("TUYỆT ĐỐI không viết 'bấm vào ID'", no_url_msg)
            self.assertNotIn("để người dùng bấm xem chi tiết", no_url_msg)

        with patch.dict(
            os.environ,
            {"URL_EMAIL_TEMPLATE_WEB_DETAIL": "https://econtractdev.mobifone.ai/email/{id}"},
        ):
            with_url_msg = ett._format_post_action_guidance("116", "cập nhật")
            self.assertIn("để người dùng bấm xem chi tiết", with_url_msg)


if __name__ == "__main__":
    unittest.main()
