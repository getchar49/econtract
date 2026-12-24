"""Tools for managing email templates in the eContract system.

Provides CRUD operations for organisation-level email templates:
  - get_base_email_templates:        list system-wide base templates or detail of one base template
  - get_org_email_templates:         list organisation custom templates
  - get_org_email_template_detail:   get detail of one custom template
  - create_org_email_template:       create a new custom template from a base
  - update_org_email_template:       update an existing custom template

All API calls authenticate via the user's eContract Bearer token.
"""

import html as html_lib
import logging
import os
import re
import requests
from typing import Optional

from langchain.tools import ToolRuntime, tool
from langgraph.typing import ContextT

from deerflow.agents.thread_state import ThreadState
from deerflow.tools.builtins.econtract_urls import (
    resolve_econtract_api_url,
    resolve_econtract_web_url,
)

logger = logging.getLogger(__name__)


def _build_email_template_detail_url(template_id: object) -> str:
    """Build web detail URL for an organisation email template from env pattern.

    Reads `URL_EMAIL_TEMPLATE_WEB_DETAIL`, e.g.:
      - https://<domain>/main/email-template/detail/{id}
      - https://<domain>/main/email-template/detail
    Returns empty string if env var or template_id is missing.
    """
    tid = str(template_id).strip() if template_id is not None else ""
    if not tid:
        return ""
    pattern = resolve_econtract_web_url(os.getenv("URL_EMAIL_TEMPLATE_WEB_DETAIL") or "")
    if not pattern:
        return ""
    if "{id}" in pattern:
        return pattern.replace("{id}", tid)
    return f"{pattern.rstrip('/')}/{tid}"


def _format_template_markdown_link(
    template_id: object, label: str = "Xem chi tiết mẫu email"
) -> str:
    """Format template detail URL as a Markdown link so chat UIs render it clickable."""
    detail_url = _build_email_template_detail_url(template_id)
    if not detail_url:
        return ""
    return f"[{label}]({detail_url})"


def _format_template_identity_lines(template_id: object) -> str:
    """Return standardized ID + Markdown detail link lines for org email template responses."""
    tid = str(template_id).strip() if template_id is not None else ""
    if not tid:
        return ""
    md_link = _format_template_markdown_link(tid)
    lines = f"- Mã định danh (ID): {tid}\n"
    if md_link:
        lines += f"- Liên kết mẫu: {md_link}\n"
    return lines


def _format_post_action_guidance(template_id: object, action_label: str) -> str:
    """Build post-create/update guidance that only mentions clickable links when a URL exists."""
    if _build_email_template_detail_url(template_id):
        return (
            f"⚠️ CHỈ DẪN BẮT BUỘC: Khi trả lời người dùng, hãy báo đã {action_label} mẫu email thành công "
            "kèm đầy đủ Mã định danh (ID) và Liên kết mẫu để người dùng bấm xem chi tiết."
        )
    return (
        f"⚠️ CHỈ DẪN BẮT BUỘC: Khi trả lời người dùng, hãy báo đã {action_label} mẫu email thành công "
        "kèm Mã định danh (ID). Hiện chưa có Liên kết mẫu nên CHỈ hiển thị ID dạng văn bản, "
        "TUYỆT ĐỐI không viết 'bấm vào ID' hay 'bấm vào liên kết'."
    )


def _resolve_org_template_from_base(
    token: str,
    current_html: str,
    code: str = "",
    message_id: object = None,
    variables=None,
    code_name: str = "",
) -> tuple[str, object, str]:
    """Ensure org template HTML preserves base <table> layout and missing metadata consistently.

    Shared by both `get_org_email_template_detail` and `update_org_email_template` so the
    content displayed to the user always matches the HTML that subsequent edits operate on.
    """
    resolved_html = current_html or ""
    resolved_vars = variables
    resolved_code_name = code_name or ""

    needs_html_recovery = "<table" not in resolved_html.lower()
    needs_metadata = not resolved_vars or not resolved_code_name
    if not (needs_html_recovery or needs_metadata):
        return resolved_html, resolved_vars, resolved_code_name

    target_code = str(code or "").strip().lower()
    for b_tpl in _get_raw_base_templates(token):
        b_code = str(b_tpl.get("code", "")).strip().lower()
        if (target_code and b_code == target_code) or (
            message_id is not None and b_tpl.get("id") == message_id
        ):
            if not resolved_vars:
                resolved_vars = b_tpl.get("templateVariables", {})
            if not resolved_code_name:
                resolved_code_name = b_tpl.get("codeName", "")
            if needs_html_recovery:
                base_html = b_tpl.get("mailTemplate", "") or ""
                if base_html:
                    if resolved_html.strip():
                        resolved_html, _, _ = _apply_text_edits_to_html(
                            base_html=base_html,
                            mail_template_arg=resolved_html,
                        )
                    else:
                        resolved_html = base_html
            break

    return resolved_html, resolved_vars, resolved_code_name


def _headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _format_variables(variables) -> str:
    """Format templateVariables (dict or list) into #VAR# (Mô tả) string."""
    if not variables:
        return "Không có"
    if isinstance(variables, dict):
        return ", ".join(f"#{k}# ({v})" for k, v in variables.items())
    if isinstance(variables, list):
        items = [
            f"#{v.get('name', v)}#" if isinstance(v, dict) else f"#{v}#"
            for v in variables
        ]
        return ", ".join(items)
    return str(variables)


def _extract_readable_text_from_html(html_str: str) -> str:
    """Extract clean readable text preview from HTML mailTemplate while preserving #VAR#."""
    if not html_str:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", html_str, flags=re.IGNORECASE)
    text = re.sub(r"</p>|</div>|</tr>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_lib.unescape(text)
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    return "\n".join(lines)


def _replace_text_in_html(html_str: str, old_text: str, new_text: str) -> tuple[str, bool]:
    """Replace `old_text` with `new_text` inside HTML while preserving table/block layout.

    Uses a 3-tier strategy:
      1. Exact substring match.
      2. Whitespace & HTML-entity (&nbsp;/&#160;/escaped chars) tolerant regex match.
      3. Inline-tag-tolerant regex match (allows <span>/<b>/<strong>/<i>/<em>/<u>/<font>
         between words, never crossing block or table tags).
    """
    needle = (old_text or "").strip()
    replacement = (new_text or "").strip() if new_text is not None else ""
    if not needle:
        return html_str, False

    # Tier 1: exact substring match
    if needle in html_str:
        return html_str.replace(needle, replacement, 1), True

    tokens = needle.split()
    if not tokens:
        return html_str, False

    def _token_pattern(tok: str) -> str:
        escaped_raw = re.escape(tok)
        escaped_html = re.escape(html_lib.escape(tok, quote=True))
        if escaped_raw == escaped_html:
            return escaped_raw
        return f"(?:{escaped_raw}|{escaped_html})"

    token_patterns = [_token_pattern(t) for t in tokens]

    # Tier 2: flexible whitespace / &nbsp; between tokens
    ws_sep = r"(?:\s|&nbsp;|&#160;|&#xa0;)+"
    ws_regex = re.compile(ws_sep.join(token_patterns))
    updated, count = ws_regex.subn(lambda _: replacement, html_str, count=1)
    if count > 0:
        return updated, True

    # Tier 3: allow inline formatting tags between words (never cross block/table tags)
    inline_sep = r"(?:</?(?:span|b|strong|i|em|u|font)\b[^>]*>|\s|&nbsp;|&#160;|&#xa0;)+"
    inline_regex = re.compile(inline_sep.join(token_patterns), flags=re.IGNORECASE)
    updated, count = inline_regex.subn(lambda _: replacement, html_str, count=1)
    if count > 0:
        return updated, True

    return html_str, False


def _apply_text_edits_to_html(
    base_html: str,
    mail_template_arg: str = "",
    old_text: str = "",
    new_text: str = "",
    edits: Optional[list[dict[str, str]]] = None,
) -> tuple[str, int, list[str]]:
    """Preserve full HTML structure (<table...>) while applying one or more text edits safely.

    Returns:
        Tuple of (updated_html, applied_count, failed_edits).
    """
    if not base_html:
        return mail_template_arg or "", 0, []

    updated_html = base_html
    applied_count = 0
    failed_edits: list[str] = []

    # Collect explicit edit pairs (both legacy old_text/new_text and multi-edit list)
    edit_pairs: list[tuple[str, str]] = []
    if old_text and old_text.strip() and new_text is not None:
        edit_pairs.append((old_text.strip(), new_text.strip()))
    if edits:
        for item in edits:
            if not isinstance(item, dict):
                continue
            o_txt = str(item.get("old_text", "") or "").strip()
            n_txt = item.get("new_text")
            if o_txt and n_txt is not None:
                edit_pairs.append((o_txt, str(n_txt).strip()))

    # 1. Explicit old_text -> new_text replacements
    if edit_pairs:
        for o_txt, n_txt in edit_pairs:
            updated_html, matched = _replace_text_in_html(updated_html, o_txt, n_txt)
            if matched:
                applied_count += 1
            else:
                failed_edits.append(o_txt)
        return updated_html, applied_count, failed_edits

    # 2. If mail_template_arg is empty or sentinel KEEP_BASE_HTML / KEEP_CURRENT_HTML
    if not mail_template_arg or mail_template_arg.strip() in (
        "KEEP_BASE_HTML",
        "KEEP_CURRENT_HTML",
    ):
        return updated_html, 0, []

    # 3. If mail_template_arg is already full HTML containing <table, use it directly
    if "<table" in mail_template_arg.lower():
        return mail_template_arg, 1, []

    # 4. If LLM passed modified plain text preview, match changed lines and replace inside base_html
    orig_lines = _extract_readable_text_from_html(base_html).splitlines()
    mod_lines = [
        re.sub(r"\s+", " ", line).strip()
        for line in mail_template_arg.splitlines()
        if line.strip()
    ]

    if len(orig_lines) == len(mod_lines):
        for o_line, m_line in zip(orig_lines, mod_lines):
            if o_line != m_line:
                updated_html, matched = _replace_text_in_html(updated_html, o_line, m_line)
                if matched:
                    applied_count += 1
                else:
                    failed_edits.append(o_line)

    return updated_html, applied_count, failed_edits


def _get_raw_base_templates(token: str, keyword: str = "") -> list:
    """Helper to fetch raw base templates list from API."""
    url = resolve_econtract_api_url("URL_GET_BASE_EMAIL_TEMPLATES")
    if not url:
        return []
    try:
        resp = requests.get(
            url, headers=_headers(token), params={"keyword": keyword or ""}, timeout=15
        )
        if resp.status_code == 200:
            data = resp.json()
            return (
                data
                if isinstance(data, list)
                else data.get("data", data.get("entities", []))
            )
    except requests.RequestException as e:
        logger.error("Failed to fetch raw base templates: %s", str(e))
    return []


def _get_raw_org_templates(token: str) -> list:
    """Helper to fetch raw organisation custom templates list from API."""
    url = resolve_econtract_api_url("URL_LIST_ORG_EMAIL_TEMPLATES")
    if not url:
        return []
    try:
        resp = requests.get(url, headers=_headers(token), timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            return (
                data
                if isinstance(data, list)
                else data.get("data", data.get("entities", []))
            )
    except requests.RequestException as e:
        logger.error("Failed to fetch raw org templates: %s", str(e))
    return []


# ---------------------------------------------------------------------------
# 1. Base (system) email templates
# ---------------------------------------------------------------------------

def _fetch_base_email_templates(
    token: str, keyword: str = "", template_code: str = ""
) -> str:
    """GET /service/api/v1/notification/get-template-email?keyword=..."""
    url = resolve_econtract_api_url("URL_GET_BASE_EMAIL_TEMPLATES")
    if not url:
        return "Lỗi: Không tìm thấy URL_GET_BASE_EMAIL_TEMPLATES trong biến môi trường."

    params = {"keyword": keyword or ""}
    logger.info(
        "Base email templates URL: %s | params: %s | template_code: %s",
        url,
        params,
        template_code,
    )

    try:
        resp = requests.get(url, headers=_headers(token), params=params, timeout=15)
        if resp.status_code != 200:
            logger.error("API Error %s: %s", resp.status_code, resp.text)
            return f"Lỗi: API trả về mã {resp.status_code}."

        data = resp.json()
        templates = (
            data
            if isinstance(data, list)
            else data.get("data", data.get("entities", []))
        )

        if not templates:
            return "Không tìm thấy mẫu email gốc nào."

        # Lấy danh sách mẫu tổ chức đã tạo để kiểm tra trùng lặp (Cột I Bước 5: Không được trùng mẫu đã tạo trước đó)
        org_templates = _get_raw_org_templates(token)
        existing_org_map = {}
        for org_tpl in org_templates:
            org_code = str(org_tpl.get("code", "")).strip().lower()
            if org_code:
                existing_org_map[org_code] = org_tpl

        # Filter by template_code or codeName if requested (Bước 2: sau khi user chọn 1 mẫu)
        if template_code and template_code.strip():
            target = template_code.strip().lower()
            matched = [
                tpl
                for tpl in templates
                if str(tpl.get("code", "")).lower() == target
                or str(tpl.get("codeName", "")).lower() == target
                or target in str(tpl.get("codeName", "")).lower()
                or target in str(tpl.get("name", "")).lower()
            ]
            if matched:
                tpl = matched[0]
                code_name = tpl.get("codeName") or tpl.get("name", "Không có tên")
                subject_name = tpl.get("name", "")
                code = tpl.get("code", "")
                base_id = tpl.get("id", "")
                mail_template = tpl.get("mailTemplate", "")
                readable_preview = _extract_readable_text_from_html(mail_template)
                var_str = _format_variables(
                    tpl.get("templateVariables", tpl.get("available_variables"))
                )

                # Nếu mẫu này ĐÃ TỒN TẠI trong tổ chức: Cảnh báo ngay ở Bước 2 để người dùng không mất công nhập Bước 3, 4
                if code.lower() in existing_org_map:
                    ex_tpl = existing_org_map[code.lower()]
                    ex_id = ex_tpl.get("id", "")
                    ex_name = ex_tpl.get("name", "")
                    ex_link = _format_template_markdown_link(ex_id)
                    ex_link_line = f"- Liên kết mẫu: {ex_link}\n" if ex_link else ""
                    available_new = [
                        t.get("codeName") or t.get("name", "")
                        for t in templates
                        if str(t.get("code", "")).strip().lower() not in existing_org_map
                    ]
                    return (
                        f"⚠️ PHÁT HIỆN MẪU ĐÃ TỒN TẠI TRONG TỔ CHỨC (ĐIỀU KIỆN NGOẠI LỆ):\n"
                        f"- Mẫu email '{code_name}' (mã `{code}`) ĐÃ ĐƯỢC KHỞI TẠO TRƯỚC ĐÓ trong tổ chức với ID={ex_id} (Tiêu đề hiện tại: `{ex_name}`).\n"
                        f"{ex_link_line}"
                        f"- Theo quy định nghiệp vụ: 'Mẫu email mới khởi tạo không được trùng với mẫu email đã tạo trước đó'.\n\n"
                        f"⚠️ CHỈ DẪN BẮT BUỘC CHO AGENT:\n"
                        f"Hãy thông báo ngay cho người dùng biết mẫu '{code_name}' đã được khởi tạo trước đó trên hệ thống (ID: {ex_id}"
                        + (f", Liên kết: {ex_link}" if ex_link else "")
                        + f"), nên không thể khởi tạo trùng mới. Hỏi người dùng xem anh/chị muốn:\n"
                        f"1. Chuyển sang **Chỉnh sửa mẫu email** '{code_name}' (ID: {ex_id}) này, hay\n"
                        f"2. Chọn một mẫu email khác **chưa được khởi tạo** trong tổ chức (bao gồm: {', '.join(available_new)})."
                    )

                # Mẫu chưa tồn tại -> Đi tiếp Bước 2 bình thường
                return (
                    f"📧 CHI TIẾT MẪU EMAIL GỐC ĐÃ CHỌN:\n"
                    f"- Tên mẫu (codeName): {code_name}\n"
                    f"- Mã mẫu gốc (code): {code} (messageId gốc: {base_id})\n"
                    f"- Tiêu đề gợi ý (name): {subject_name}\n"
                    f"- Biến khả dụng: {var_str}\n"
                    f"- Nội dung mẫu hiển thị (tóm tắt văn bản từ HTML):\n{readable_preview}\n\n"
                    f"⚠️ CHỈ DẪN BẮT BUỘC CHO AGENT (TUÂN THỦ TUYỆT ĐỐI TỪNG BƯỚC):\n"
                    f"1. LƯU Ý QUAN TRỌNG: Giao diện Web KHÔNG hiển thị nội dung ToolMessage này cho người dùng. Vì vậy bạn TUYỆT ĐỐI KHÔNG ĐƯỢC nói 'đã được cung cấp ở trên' hay 'như danh sách ở trên'.\n"
                    f"2. NẾU người dùng vừa mới chọn mẫu '{code_name}' (chưa xác nhận tiêu đề): Bạn CHỈ ĐƯỢC phép trả lời đúng 1 câu sau và DỪNG LẠI đợi người dùng phản hồi:\n"
                    f"   'Với mẫu email {code_name}, tiêu đề gợi ý của email là: {subject_name}, anh/chị có muốn sửa lại?'\n"
                    f"   (TUYỆT ĐỐI KHÔNG hiển thị biến khả dụng, KHÔNG hiển thị nội dung mẫu, và KHÔNG hỏi câu số 2 về chỉnh sửa nội dung ở lượt này!).\n"
                    f"3. CHỈ KHI người dùng đã trả lời 'Không' (hoặc đã nhập tiêu đề mới): Bạn mới in trực tiếp 'Nội dung mẫu hiển thị' và 'Biến khả dụng' ra tin nhắn cho người dùng theo đúng mẫu:\n"
                    f"   'Nội dung mẫu:\n{readable_preview}\n\nAnh/chị có muốn sửa lại nội dung mẫu với các biến sử dụng bao gồm: {var_str} không?'\n"
                    f"4. KHI người dùng trả lời câu hỏi sửa nội dung:\n"
                    f"   - Nếu người dùng trả lời 'Không' (giữ nguyên nội dung mẫu gốc): Bạn BẮT BUỘC PHẢI GỌI TOOL `create_org_email_template(code='{code}', name=<tiêu_đề_đã_chốt>, mail_template='KEEP_BASE_HTML')`.\n"
                    f"   - Nếu người dùng trả lời 'Có' kèm câu chữ muốn sửa: Bạn gọi `create_org_email_template(code='{code}', name=<tiêu_đề_đã_chốt>, old_text=<câu_cũ>, new_text=<câu_mới>)`.\n"
                    f"   - TUYỆT ĐỐI KHÔNG ĐƯỢC tự ý trả lời 'Mẫu email mới đã được tạo thành công' nếu chưa gọi tool `create_org_email_template`!"
                )

        # Mặc định ở Bước 1: Liệt kê danh sách tên mẫu
        template_names = [
            tpl.get("codeName") or tpl.get("name", "Không có tên")
            for tpl in templates
        ]
        result = (
            "📧 Dữ liệu danh sách mẫu email gốc từ hệ thống "
            "(Giao diện Web KHÔNG hiển thị kết quả tool này cho người dùng, bạn BẮT BUỘC phải in danh sách này ra câu trả lời):\n"
        )
        for idx, tpl in enumerate(templates, start=1):
            code_name = tpl.get("codeName") or tpl.get("name", "Không có tên")
            code = str(tpl.get("code", tpl.get("id", "")))
            status_tag = (
                " [ĐÃ TẠO TRONG TỔ CHỨC]"
                if code.lower() in existing_org_map
                else " [Chưa tạo - Có thể khởi tạo mới]"
            )
            result += f"{idx}. Tên mẫu: {code_name} (Mã: {code}){status_tag}\n"

        result += (
            "\n⚠️ CHỈ DẪN BẮT BUỘC CHO AGENT Ở BƯỚC 1 (TUÂN THỦ TUYỆT ĐỐI):\n"
            "1. Giao diện web KHÔNG hiển thị kết quả của tool này cho người dùng. Vì vậy bạn TUYỆT ĐỐI KHÔNG ĐƯỢC nói 'từ danh sách trên', mà PHẢI in trực tiếp danh sách Tên mẫu tiếng Việt ra câu trả lời.\n"
            f"2. Hãy trả lời theo đúng mẫu kịch bản sau:\n"
            f"   'Anh/chị muốn tạo mẫu email mới. Để bắt đầu, vui lòng chọn mẫu email cần khởi tạo, mẫu email bao gồm: {', '.join(template_names)}.'\n"
            "3. DỪNG LẠI NGAY sau khi liệt kê danh sách để đợi người dùng chọn mẫu. TUYỆT ĐỐI KHÔNG hỏi trước về việc thay đổi tiêu đề hay chỉnh sửa nội dung ở bước này!"
        )
        return result

    except requests.RequestException as e:
        logger.error("Request failed: %s", str(e))
        return "Lỗi: Đã xảy ra sự cố kết nối khi lấy danh sách mẫu email gốc."


@tool("get_base_email_templates")
def get_base_email_templates(
    runtime: ToolRuntime[ContextT, ThreadState],
    keyword: Optional[str] = "",
    template_code: Optional[str] = "",
) -> str:
    """Lấy danh sách mẫu email gốc (mẫu hệ thống) hoặc xem chi tiết 1 mẫu gốc trên eContract.

    BẮT BUỘC GỌI TOOL NÀY ĐẦU TIÊN khi người dùng yêu cầu "Tạo email mới", "Tạo mẫu email mới",
    hoặc muốn xem danh sách mẫu email gốc.

    Quy trình bắt buộc (Đi từng bước một, KHÔNG hỏi gộp):
    1. Bước 1: Gọi `get_base_email_templates()` -> BẮT BUỘC in toàn bộ danh sách "Tên mẫu email" (`codeName`) ra câu trả lời cho người dùng chọn (vì người dùng không nhìn thấy kết quả tool) và dừng lại đợi người dùng chọn. Không hỏi sửa tiêu đề/nội dung ở Bước 1.
    2. Bước 2: Khi người dùng chọn 1 mẫu -> Gọi `get_base_email_templates(template_code=...)` -> Nếu mẫu chưa tồn tại, chỉ hiển thị Tiêu đề gợi ý (`name`) và hỏi người dùng có muốn sửa lại tiêu đề không. (Nếu mẫu đã tồn tại trong tổ chức, báo ngay cho người dùng biết theo chỉ dẫn).
    3. Bước 3: Sau khi người dùng chốt tiêu đề -> Hiển thị trực tiếp Nội dung mẫu + Biến khả dụng ra câu trả lời (không được nói 'đã cung cấp ở trên') và hỏi người dùng có muốn sửa lại nội dung không.
    4. Bước 4: Sau khi người dùng chốt nội dung (kể cả khi người dùng trả lời 'Không' tức là giữ nguyên nội dung mẫu) -> BẮT BUỘC gọi tool `create_org_email_template` để lưu vào hệ thống. Không bao giờ được báo tạo thành công nếu chưa gọi tool `create_org_email_template`.

    Args:
        keyword: Từ khóa tìm kiếm mẫu email (tùy chọn).
        template_code: Mã `code` hoặc tên mẫu `codeName` nếu chỉ muốn lấy chi tiết 1 mẫu cụ thể ở Bước 2 (tùy chọn).
    """
    token = runtime.config.get("configurable", {}).get("token_authorization")
    if not token:
        return "Lỗi: Không tìm thấy token xác thực."
    return _fetch_base_email_templates(
        token, keyword=keyword or "", template_code=template_code or ""
    )


# ---------------------------------------------------------------------------
# 2. Organisation custom email templates (list)
# ---------------------------------------------------------------------------

def _fetch_org_email_templates(token: str) -> str:
    """GET /service/api/v1/notification/list-org-message"""
    url = resolve_econtract_api_url("URL_LIST_ORG_EMAIL_TEMPLATES")
    if not url:
        return "Lỗi: Không tìm thấy URL_LIST_ORG_EMAIL_TEMPLATES trong biến môi trường."

    logger.info("Org email templates URL: %s", url)

    try:
        resp = requests.get(url, headers=_headers(token), timeout=15)
        if resp.status_code != 200:
            logger.error("API Error %s: %s", resp.status_code, resp.text)
            return f"Lỗi: API trả về mã {resp.status_code}."

        data = resp.json()
        templates = (
            data
            if isinstance(data, list)
            else data.get("data", data.get("entities", []))
        )

        if not templates:
            return "Tổ chức chưa có mẫu email tùy chỉnh nào."

        result = (
            "📧 Danh sách mẫu email tùy chỉnh của tổ chức "
            "(Người dùng không nhìn thấy kết quả tool này, bạn BẮT BUỘC phải in danh sách dưới đây ra câu trả lời):\n"
        )
        for idx, tpl in enumerate(templates, start=1):
            name = tpl.get("name", "Không có tên")
            tpl_id = tpl.get("id", "")
            code_name = tpl.get("codeName", tpl.get("code", ""))
            md_link = _format_template_markdown_link(tpl_id, label="Xem mẫu")
            link_part = f" — {md_link}" if md_link else ""
            result += f"\n{idx}. Tên mẫu: {code_name} — Tiêu đề: {name} (ID: {tpl_id}){link_part}\n"

        result += (
            "\n⚠️ CHỈ DẪN BẮT BUỘC: Hãy in danh sách các mẫu email trên ra câu trả lời (kèm mã định danh ID và liên kết mẫu nếu có) và hỏi: "
            "'Anh/chị vui lòng chọn tên mẫu email cần chỉnh sửa.'"
        )
        return result

    except requests.RequestException as e:
        logger.error("Request failed: %s", str(e))
        return "Lỗi: Đã xảy ra sự cố kết nối khi lấy danh sách mẫu email tổ chức."


@tool("get_org_email_templates")
def get_org_email_templates(
    runtime: ToolRuntime[ContextT, ThreadState],
) -> str:
    """Lấy danh sách mẫu email tùy chỉnh của tổ chức hiện tại.

    Sử dụng tool này đầu tiên khi người dùng muốn xem các mẫu email đã tạo
    trước đó trong tổ chức, hoặc khi người dùng yêu cầu chỉnh sửa/cập nhật mẫu email.
    """
    token = runtime.config.get("configurable", {}).get("token_authorization")
    if not token:
        return "Lỗi: Không tìm thấy token xác thực."
    return _fetch_org_email_templates(token)


# ---------------------------------------------------------------------------
# 3. Organisation email template detail
# ---------------------------------------------------------------------------

def _fetch_org_email_template_detail(token: str, template_id: str) -> str:
    """GET /service/api/v1/notification/org-message/{id}"""
    base_url = resolve_econtract_api_url("URL_ORG_EMAIL_TEMPLATE_DETAIL")
    if not base_url:
        return "Lỗi: Không tìm thấy URL_ORG_EMAIL_TEMPLATE_DETAIL trong biến môi trường."

    url = f"{base_url}/{template_id}"
    logger.info("Org email template detail URL: %s", url)

    try:
        resp = requests.get(url, headers=_headers(token), timeout=15)
        if resp.status_code == 404:
            return f"Không tìm thấy mẫu email với ID {template_id}."
        if resp.status_code != 200:
            logger.error("API Error %s: %s", resp.status_code, resp.text)
            return f"Lỗi: API trả về mã {resp.status_code}."

        tpl = resp.json()
        if "data" in tpl and isinstance(tpl["data"], dict):
            tpl = tpl["data"]

        name = tpl.get("name", "Không có tên")
        mail_template = tpl.get("mailTemplate", tpl.get("body_template", "")) or ""
        code = tpl.get("code", "")
        code_name = tpl.get("codeName", "")
        variables = tpl.get("templateVariables", tpl.get("available_variables", {}))

        # Đồng bộ khung HTML (<table>) và metadata từ mẫu gốc nếu mẫu tổ chức bị thiếu hoặc mất HTML
        mail_template, variables, code_name = _resolve_org_template_from_base(
            token=token,
            current_html=mail_template,
            code=code,
            message_id=tpl.get("messageId"),
            variables=variables,
            code_name=code_name,
        )

        readable_preview = _extract_readable_text_from_html(mail_template)
        var_str = _format_variables(variables)
        md_link = _format_template_markdown_link(template_id)

        result = f"📧 Chi tiết mẫu email tùy chỉnh (Mã định danh ID: {template_id})\n"
        if md_link:
            result += f"- Liên kết mẫu: {md_link}\n"
        if code_name:
            result += f"- Tên mẫu gốc: {code_name}\n"
        if code:
            result += f"- Mã mẫu gốc (code): {code}\n"
        result += f"- Tiêu đề hiện tại (name): {name}\n"
        result += f"- Biến khả dụng: {var_str}\n"
        result += f"- Nội dung hiện tại (toàn văn):\n{readable_preview}\n\n"
        result += (
            "⚠️ CHỈ DẪN BẮT BUỘC:\n"
            "1. Giao diện Web không hiển thị kết quả tool này cho người dùng. Hãy in trực tiếp Mã định danh (ID), Liên kết mẫu (chỉ khi tool có trả về URL), Tiêu đề, TOÀN BỘ Nội dung hiện tại (nguyên văn, KHÔNG tự tóm tắt hay rút gọn) và Biến khả dụng của mẫu email này ra câu trả lời và hỏi: 'Anh/chị muốn chỉnh sửa thông tin gì?'\n"
            "2. Khi người dùng yêu cầu sửa Tiêu đề hoặc sửa Nội dung, bạn BẮT BUỘC gọi tool `update_org_email_template` (nếu chỉ sửa tiêu đề thì truyền `mail_template='KEEP_CURRENT_HTML'`; nếu sửa 1 câu/đoạn trong nội dung thì truyền `old_text` và `new_text`; nếu sửa nhiều đoạn cùng lúc thì truyền `edits=[{\"old_text\": ..., \"new_text\": ...}, ...]`)."
        )

        return result

    except requests.RequestException as e:
        logger.error("Request failed: %s", str(e))
        return "Lỗi: Đã xảy ra sự cố kết nối khi lấy chi tiết mẫu email."


@tool("get_org_email_template_detail")
def get_org_email_template_detail(
    runtime: ToolRuntime[ContextT, ThreadState],
    template_id: str,
) -> str:
    """Lấy chi tiết một mẫu email tùy chỉnh của tổ chức theo ID.

    Sử dụng tool này sau khi người dùng chọn 1 mẫu từ danh sách `get_org_email_templates`
    để xem tiêu đề, nội dung và danh sách biến trước khi chỉnh sửa.

    Args:
        template_id: ID của mẫu email tùy chỉnh cần xem chi tiết.
    """
    token = runtime.config.get("configurable", {}).get("token_authorization")
    if not token:
        return "Lỗi: Không tìm thấy token xác thực."
    return _fetch_org_email_template_detail(token, template_id)


# ---------------------------------------------------------------------------
# 4. Create organisation email template
# ---------------------------------------------------------------------------

def _create_org_email_template(
    token: str,
    code: str,
    name: str,
    mail_template: str = "KEEP_BASE_HTML",
    old_text: str = "",
    new_text: str = "",
    edits: Optional[list[dict[str, str]]] = None,
) -> str:
    """POST /service/api/v1/notification/create-org-message"""
    url = resolve_econtract_api_url("URL_CREATE_ORG_EMAIL_TEMPLATE")
    if not url:
        return "Lỗi: Không tìm thấy URL_CREATE_ORG_EMAIL_TEMPLATE trong biến môi trường."

    # 1. Kiểm tra xem mẫu này đã tồn tại trong tổ chức chưa (Cột I Bước 5: Không được trùng mẫu đã tạo trước đó)
    org_templates = _get_raw_org_templates(token)
    for org_tpl in org_templates:
        if str(org_tpl.get("code", "")).strip().lower() == code.strip().lower():
            ex_id = org_tpl.get("id", "")
            ex_code_name = org_tpl.get("codeName") or code
            ex_name = org_tpl.get("name", "")
            ex_link = _format_template_markdown_link(ex_id)
            logger.warning(
                "Template code '%s' already exists in org (id=%s, name='%s')",
                code,
                ex_id,
                ex_name,
            )
            return (
                f"⚠️ Mẫu email '{ex_code_name}' (mã `{code}`) đã được khởi tạo trước đó trong tổ chức (ID: {ex_id}, Tiêu đề hiện tại: `{ex_name}`"
                + (f", Liên kết: {ex_link}" if ex_link else "")
                + ").\n"
                f"Theo quy định hệ thống, mẫu email mới khởi tạo không được trùng với mẫu email đã tạo trước đó.\n"
                f"Hãy thông báo cho người dùng biết mẫu này đã tồn tại và hỏi xem anh/chị muốn chuyển sang Chỉnh sửa mẫu email này (ID: {ex_id}) hay chọn một mẫu email gốc khác chưa được tạo."
            )

    # 2. Tra cứu mẫu gốc từ get-template-email để lấy messageId (id gốc) và mailTemplate HTML chuẩn
    base_templates = _get_raw_base_templates(token)
    matched_base = None
    for b_tpl in base_templates:
        if (
            str(b_tpl.get("code", "")).strip().lower() == code.strip().lower()
            or str(b_tpl.get("codeName", "")).strip().lower() == code.strip().lower()
        ):
            matched_base = b_tpl
            break

    final_html = mail_template
    body = {
        "code": matched_base.get("code", code) if matched_base else code,
        "name": name,
        "mailTemplate": final_html,
    }

    if matched_base:
        base_html = matched_base.get("mailTemplate", "")
        final_html, _, failed_edits = _apply_text_edits_to_html(
            base_html=base_html,
            mail_template_arg=mail_template,
            old_text=old_text,
            new_text=new_text,
            edits=edits,
        )
        if failed_edits:
            readable_cur = _extract_readable_text_from_html(base_html)
            return (
                "⚠️ Không tìm thấy đoạn văn bản cần sửa trong nội dung mẫu gốc nên CHƯA tạo mẫu:\n"
                f"- Đoạn không khớp: {', '.join(repr(x) for x in failed_edits)}\n"
                f"- Nội dung mẫu gốc hiện tại:\n{readable_cur}\n\n"
                "Hãy đối chiếu lại đúng câu chữ hiện có trong nội dung mẫu rồi gọi lại `create_org_email_template`."
            )
        body["mailTemplate"] = final_html
        body["messageId"] = matched_base.get("id")
        body["codeName"] = matched_base.get("codeName")
        body["type"] = matched_base.get("type")

    logger.info(
        "Create org email template URL: %s | code: %s | messageId: %s | name: %s",
        url,
        body.get("code"),
        body.get("messageId"),
        name,
    )

    try:
        resp = requests.post(url, headers=_headers(token), json=body, timeout=15)
        logger.info(
            "Create org email template response [%s]: %s",
            resp.status_code,
            resp.text[:500] if resp.text else "<empty>",
        )

        if resp.status_code in (200, 201):
            try:
                result_data = resp.json()
            except ValueError:
                result_data = {}

            if isinstance(result_data, dict) and result_data.get("status") in (
                400,
                404,
                409,
                500,
            ):
                return f"Lỗi từ hệ thống eContract: {result_data}"

            new_id = ""
            if isinstance(result_data, dict):
                if result_data.get("id") is not None:
                    new_id = str(result_data.get("id"))
                elif isinstance(result_data.get("data"), dict) and result_data["data"].get("id") is not None:
                    new_id = str(result_data["data"].get("id"))
                elif isinstance(result_data.get("entity"), dict) and result_data["entity"].get("id") is not None:
                    new_id = str(result_data["entity"].get("id"))

            # Fallback: nếu API tạo mới không trả ID trong response body, tự tra lại từ list-org-message theo code
            if not new_id:
                target_code = str(body.get("code", code)).strip().lower()
                for refreshed_tpl in _get_raw_org_templates(token):
                    if str(refreshed_tpl.get("code", "")).strip().lower() == target_code:
                        if refreshed_tpl.get("id") is not None:
                            new_id = str(refreshed_tpl.get("id"))
                        break

            out = (
                f"✅ Đã tạo mẫu email thành công!\n"
                f"- Tên mẫu: {body.get('codeName', code)}\n"
                f"- Tiêu đề: {name}\n"
                f"- Mã mẫu gốc: {body.get('code')}\n"
                f"{_format_template_identity_lines(new_id)}"
                f"\n{_format_post_action_guidance(new_id, 'tạo')}"
            )
            return out

        if resp.status_code == 409:
            return (
                f"Lỗi: Mẫu email với mã '{code}' đã tồn tại trong tổ chức. "
                "Vui lòng dùng chức năng chỉnh sửa mẫu email của tổ chức (get_org_email_templates -> update_org_email_template)."
            )

        logger.error("API Error %s: %s", resp.status_code, resp.text)
        return f"Lỗi: API trả về mã {resp.status_code}. Chi tiết: {resp.text}"

    except requests.RequestException as e:
        logger.error("Request failed: %s", str(e))
        return "Lỗi: Đã xảy ra sự cố kết nối khi tạo mẫu email."


@tool("create_org_email_template")
def create_org_email_template(
    runtime: ToolRuntime[ContextT, ThreadState],
    code: str,
    name: str,
    mail_template: str = "KEEP_BASE_HTML",
    old_text: Optional[str] = "",
    new_text: Optional[str] = "",
    edits: Optional[list[dict[str, str]]] = None,
) -> str:
    """Lưu/Tạo mẫu email tùy chỉnh mới cho tổ chức dựa trên một mẫu gốc.

    CẢNH BÁO QUAN TRỌNG:
    - TUYỆT ĐỐI KHÔNG gọi tool này ngay khi người dùng mới yêu cầu "Tạo email mới" hoặc "Tạo mẫu email mới".
    - CHỈ gọi tool này ở bước cuối cùng SAU KHI:
      1. Đã gọi `get_base_email_templates` để người dùng chọn mẫu gốc.
      2. Đã hỏi người dùng xác nhận/chỉnh sửa Tiêu đề (`name`).
      3. Đã hiển thị nội dung mẫu + biến khả dụng và người dùng đã xác nhận/chỉnh sửa Nội dung.
    - Khi người dùng xác nhận không sửa nội dung (trả lời 'Không'), truyền `mail_template='KEEP_BASE_HTML'` để hệ thống giữ nguyên HTML gốc.
    - Khi người dùng muốn sửa 1 câu/đoạn trong nội dung, truyền `old_text` và `new_text`; nếu sửa nhiều đoạn cùng lúc, truyền danh sách `edits=[{"old_text": ..., "new_text": ...}, ...]`.

    Args:
        code: Mã `code` của mẫu email gốc (ví dụ: 'contract_transfer_config').
        name: Tiêu đề email mới đã được người dùng xác nhận (giữ nguyên các biến dạng #VAR# nếu có).
        mail_template: Truyền 'KEEP_BASE_HTML' nếu giữ nguyên nội dung gốc, hoặc truyền nội dung mới.
        old_text: Đoạn văn bản gốc cần thay thế trong nội dung email (nếu sửa 1 đoạn).
        new_text: Đoạn văn bản mới thay thế cho `old_text` (nếu sửa 1 đoạn).
        edits: Danh sách các cặp `{"old_text": "...", "new_text": "..."}` khi người dùng muốn sửa nhiều đoạn cùng lúc.
    """
    token = runtime.config.get("configurable", {}).get("token_authorization")
    if not token:
        return "Lỗi: Không tìm thấy token xác thực."

    if not name or not name.strip():
        return "Lỗi: Tiêu đề email không được để trống."
    if not mail_template or not mail_template.strip():
        mail_template = "KEEP_BASE_HTML"

    return _create_org_email_template(
        token,
        code.strip(),
        name.strip(),
        mail_template.strip(),
        old_text=(old_text or "").strip(),
        new_text=(new_text or "").strip(),
        edits=edits,
    )


# ---------------------------------------------------------------------------
# 5. Update organisation email template
# ---------------------------------------------------------------------------

def _update_org_email_template(
    token: str,
    template_id: str,
    name: str,
    mail_template: str = "KEEP_CURRENT_HTML",
    old_text: str = "",
    new_text: str = "",
    edits: Optional[list[dict[str, str]]] = None,
) -> str:
    """PUT /service/api/v1/notification/update-org-message/{id}"""
    base_url = resolve_econtract_api_url("URL_UPDATE_ORG_EMAIL_TEMPLATE")
    detail_base_url = resolve_econtract_api_url("URL_ORG_EMAIL_TEMPLATE_DETAIL")
    if not base_url:
        return "Lỗi: Không tìm thấy URL_UPDATE_ORG_EMAIL_TEMPLATE trong biến môi trường."

    url = f"{base_url}/{template_id}"

    # 1. Lấy bản ghi hiện tại từ org-message/{id} để giữ nguyên các trường metadata (id, orgId, messageId, code, codeName) và HTML gốc
    existing_tpl = {}
    if detail_base_url:
        try:
            d_resp = requests.get(
                f"{detail_base_url}/{template_id}", headers=_headers(token), timeout=15
            )
            if d_resp.status_code == 200:
                d_json = d_resp.json()
                existing_tpl = (
                    d_json["data"]
                    if isinstance(d_json, dict) and isinstance(d_json.get("data"), dict)
                    else (d_json if isinstance(d_json, dict) else {})
                )
        except requests.RequestException as e:
            logger.warning("Could not fetch existing org template detail: %s", str(e))

    current_html = existing_tpl.get("mailTemplate", "") or ""
    code = existing_tpl.get("code", "")

    # Đồng bộ khung HTML (<table>) từ mẫu gốc giống hệt get_org_email_template_detail
    current_html, _, _ = _resolve_org_template_from_base(
        token=token,
        current_html=current_html,
        code=code,
        message_id=existing_tpl.get("messageId"),
    )

    final_html, _, failed_edits = _apply_text_edits_to_html(
        base_html=current_html,
        mail_template_arg=mail_template,
        old_text=old_text,
        new_text=new_text,
        edits=edits,
    )
    if failed_edits:
        readable_cur = _extract_readable_text_from_html(current_html)
        return (
            f"⚠️ Không tìm thấy đoạn văn bản cần sửa trong mẫu email (ID: {template_id}) nên CHƯA lưu thay đổi:\n"
            f"- Đoạn không khớp: {', '.join(repr(x) for x in failed_edits)}\n"
            f"- Nội dung hiện tại của mẫu:\n{readable_cur}\n\n"
            "Hãy đối chiếu lại đúng câu chữ hiện có trong nội dung mẫu rồi gọi lại `update_org_email_template`."
        )

    body = dict(existing_tpl) if existing_tpl else {}
    body["name"] = name
    body["mailTemplate"] = final_html

    logger.info(
        "Update org email template URL: %s | name: %s | has_table_html: %s",
        url,
        name,
        "<table" in final_html.lower(),
    )

    try:
        resp = requests.put(url, headers=_headers(token), json=body, timeout=15)
        logger.info(
            "Update org email template response [%s]: %s",
            resp.status_code,
            resp.text[:500] if resp.text else "<empty>",
        )

        if resp.status_code == 200:
            readable_after = _extract_readable_text_from_html(final_html)
            return (
                f"✅ Đã cập nhật mẫu email thành công!\n"
                f"{_format_template_identity_lines(template_id)}"
                f"- Tiêu đề mới: {name}\n"
                f"- Nội dung sau khi cập nhật:\n{readable_after}\n\n"
                f"{_format_post_action_guidance(template_id, 'cập nhật')}"
            )

        if resp.status_code == 404:
            return f"Không tìm thấy mẫu email với ID {template_id}."

        logger.error("API Error %s: %s", resp.status_code, resp.text)
        return f"Lỗi: API trả về mã {resp.status_code}. Chi tiết: {resp.text}"

    except requests.RequestException as e:
        logger.error("Request failed: %s", str(e))
        return "Lỗi: Đã xảy ra sự cố kết nối khi cập nhật mẫu email."


@tool("update_org_email_template")
def update_org_email_template(
    runtime: ToolRuntime[ContextT, ThreadState],
    template_id: str,
    name: str,
    mail_template: str = "KEEP_CURRENT_HTML",
    old_text: Optional[str] = "",
    new_text: Optional[str] = "",
    edits: Optional[list[dict[str, str]]] = None,
) -> str:
    """Cập nhật mẫu email tùy chỉnh đã có của tổ chức.

    CHỈ gọi tool này sau khi đã xem chi tiết mẫu qua `get_org_email_template_detail`
    và người dùng đã xác nhận thông tin tiêu đề/nội dung muốn sửa.

    QUY TẮC BẢO TOÀN ĐỊNH DẠNG HTML:
    - Nếu người dùng CHỈ sửa tiêu đề: truyền `name` là tiêu đề mới và đặt `mail_template='KEEP_CURRENT_HTML'`.
    - Nếu người dùng sửa 1 câu/đoạn chữ trong nội dung: truyền `old_text` (câu cũ cần sửa) và `new_text` (câu mới).
    - Nếu người dùng sửa nhiều đoạn cùng lúc: truyền `edits=[{"old_text": ..., "new_text": ...}, ...]`.

    Args:
        template_id: ID của mẫu email cần cập nhật (ví dụ: '52').
        name: Tiêu đề email (nếu không đổi tiêu đề thì truyền lại tiêu đề hiện tại của mẫu).
        mail_template: Đặt 'KEEP_CURRENT_HTML' để giữ nguyên cấu trúc HTML hiện tại, hoặc truyền nội dung mới.
        old_text: Câu/đoạn văn bản cũ trong nội dung cần thay thế (nếu sửa 1 đoạn).
        new_text: Câu/đoạn văn bản mới dùng để thay thế cho `old_text` (nếu sửa 1 đoạn).
        edits: Danh sách các cặp `{"old_text": "...", "new_text": "..."}` khi người dùng sửa nhiều đoạn cùng lúc.
    """
    token = runtime.config.get("configurable", {}).get("token_authorization")
    if not token:
        return "Lỗi: Không tìm thấy token xác thực."

    if not name or not name.strip():
        return "Lỗi: Tiêu đề email không được để trống."
    if not mail_template or not mail_template.strip():
        mail_template = "KEEP_CURRENT_HTML"

    return _update_org_email_template(
        token,
        str(template_id).strip(),
        name.strip(),
        mail_template.strip(),
        old_text=(old_text or "").strip(),
        new_text=(new_text or "").strip(),
        edits=edits,
    )