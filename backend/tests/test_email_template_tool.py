"""Offline unit tests for email_template_tool (YC1)."""

from __future__ import annotations

import os
import sys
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
    def test_parse_positive_int_id(self):
        self.assertEqual(ett._parse_positive_int_id(52), 52)
        self.assertEqual(ett._parse_positive_int_id("2147483647"), 2_147_483_647)
        self.assertIsNone(ett._parse_positive_int_id(0))
        self.assertIsNone(ett._parse_positive_int_id(-5))
        self.assertIsNone(ett._parse_positive_int_id("052"))
        self.assertIsNone(ett._parse_positive_int_id(True))
        self.assertIsNone(ett._parse_positive_int_id(2_147_483_648))
        self.assertIsNone(ett._parse_positive_int_id("abc"))
        self.assertIsNone(ett._parse_positive_int_id(None))

    def test_record_email_template_id(self):
        sse_action = {}
        ett._record_email_template_id({"_sse_action": sse_action}, "108")
        self.assertEqual(sse_action["email_template_id"], 108)

        sse_invalid = {}
        ett._record_email_template_id({"_sse_action": sse_invalid}, "0")
        self.assertNotIn("email_template_id", sse_invalid)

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

    def test_create_org_email_template_fallbacks_to_list_for_id_and_records_sse(self):
        env = {
            "URL_CREATE_ORG_EMAIL_TEMPLATE": "http://mock/create-org-message",
            "URL_LIST_ORG_EMAIL_TEMPLATES": "http://mock/list-org-message",
            "URL_GET_BASE_EMAIL_TEMPLATES": "http://mock/get-template-email",
        }
        base_tpl = {
            "id": 9,
            "code": "contract_sign_config",
            "codeName": "Yêu cầu ký hợp đồng",
            "name": "[Ký] #CONTRACTNAME#",
            "mailTemplate": SAMPLE_HTML,
            "type": 1,
        }
        list_calls = [
            _mock_response(200, []),
            _mock_response(200, [{"id": 205, "code": "contract_sign_config", "name": "[Ký gấp] #CONTRACTNAME#"}]),
        ]
        base_resp = _mock_response(200, [base_tpl])
        post_resp = _mock_response(200, {})
        sse_action = {}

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
                configurable={"_sse_action": sse_action},
            )

        self.assertIn("Đã tạo mẫu email thành công", res)
        self.assertIn("Mã định danh (ID): 205", res)
        self.assertNotIn("http://", res)
        self.assertNotIn("https://", res)
        self.assertEqual(sse_action["email_template_id"], 205)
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
        sse_action = {}

        with patch.dict(os.environ, env), \
             patch.object(ett.requests, "get", return_value=detail_resp), \
             patch.object(ett.requests, "put") as mock_put:
            res = ett._update_org_email_template(
                token="tok",
                template_id="52",
                name="Tiêu đề cũ",
                old_text="Đoạn không có trong email",
                new_text="Đoạn mới",
                configurable={"_sse_action": sse_action},
            )

        self.assertIn("CHƯA lưu thay đổi", res)
        self.assertNotIn("email_template_id", sse_action)
        mock_put.assert_not_called()

    def test_update_org_email_template_success_records_sse_without_url(self):
        env = {
            "URL_UPDATE_ORG_EMAIL_TEMPLATE": "http://mock/update-org-message",
            "URL_ORG_EMAIL_TEMPLATE_DETAIL": "http://mock/org-message",
        }
        detail_resp = _mock_response(
            200,
            {"id": 52, "code": "contract_transfer_config", "name": "Tiêu đề cũ", "mailTemplate": SAMPLE_HTML},
        )
        put_resp = _mock_response(200, {"status": 200})
        sse_action = {}

        with patch.dict(os.environ, env), \
             patch.object(ett.requests, "get", return_value=detail_resp), \
             patch.object(ett.requests, "put", return_value=put_resp) as mock_put:
            res = ett._update_org_email_template(
                token="tok",
                template_id="52",
                name="Tiêu đề mới",
                edits=[{"old_text": "Trân trọng cảm ơn & chúc thành công!", "new_text": "Cảm ơn Quý khách!"}],
                configurable={"_sse_action": sse_action},
            )

        self.assertIn("Đã cập nhật mẫu email thành công", res)
        self.assertIn("Mã định danh (ID): 52", res)
        self.assertNotIn("http://", res)
        self.assertNotIn("https://", res)
        self.assertEqual(sse_action["email_template_id"], 52)
        sent_body = mock_put.call_args.kwargs["json"]
        self.assertIn("<table>", sent_body["mailTemplate"])
        self.assertIn("Cảm ơn Quý khách!", sent_body["mailTemplate"])

    def test_list_and_detail_record_sse_on_detail_only_without_urls(self):
        env = {
            "URL_LIST_ORG_EMAIL_TEMPLATES": "http://mock/list-org-message",
            "URL_ORG_EMAIL_TEMPLATE_DETAIL": "http://mock/org-message",
        }
        list_resp = _mock_response(
            200,
            [{"id": 108, "code": "review", "codeName": "Yêu cầu xem xét hợp đồng", "name": "Xem xét"}],
        )
        detail_resp = _mock_response(
            200,
            {"id": 108, "code": "review", "codeName": "Yêu cầu xem xét hợp đồng", "name": "Xem xét", "mailTemplate": SAMPLE_HTML, "templateVariables": {"CONTRACTNAME": "Tên HĐ"}},
        )
        sse_action = {}

        with patch.dict(os.environ, env), patch.object(ett.requests, "get", return_value=list_resp):
            list_out = ett._fetch_org_email_templates("tok")
        self.assertIn("(ID: 108)", list_out)
        self.assertNotIn("https://", list_out)

        with patch.dict(os.environ, env), patch.object(ett.requests, "get", return_value=detail_resp):
            detail_out = ett._fetch_org_email_template_detail(
                "tok", "108", configurable={"_sse_action": sse_action}
            )
        self.assertIn("Mã định danh ID: 108", detail_out)
        self.assertNotIn("https://", detail_out)
        self.assertEqual(sse_action["email_template_id"], 108)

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

    def test_post_action_guidance_forbids_manual_url(self):
        msg = ett._format_post_action_guidance("cập nhật")
        self.assertIn("Không tự ghép hay chèn URL", msg)


if __name__ == "__main__":
    unittest.main()
