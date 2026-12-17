"""Tool for retrieving signing progress and participant/partner info of a contract.

Calls the eContract bpmn-flow API:
  GET /service/api/v1/contracts/bpmn-flow/{contractId}

Matches the official DEV BpmnFlowRes structure confirmed by PTPM:
  - createdBy: { name, role, status }
  - createdAt: "YYYY/MM/DD HH:mm:ss"
  - reasonCancel, cancelDate
  - contractStatus: int (0=Nháp, 10=Đã tạo, 20=Đang xử lý, 30=Đã ký hoàn thành, 31=Từ chối, 32=Đã hủy, 40=Đã thanh lý, 1=Sắp hết hạn, 2=Hết hạn)
  - recipients: list of dicts with:
      name, email, phone, role (int), ordering (int), status (int),
      participantName (str), participantType (int), recipientHistory (bool),
      sign_at (str|null), login_by (str), signType (list of {id, name, is_otp})
"""

import logging
import os
import requests
from collections import OrderedDict
from typing import Optional

from langchain.tools import ToolRuntime, tool
from langgraph.typing import ContextT

from deerflow.agents.thread_state import ThreadState

logger = logging.getLogger(__name__)

# Mapping recipient role codes (both int from DEV API and fallback str)
ROLE_MAPPING = {
    0: "Người tạo hợp đồng",
    1: "Người điều phối",
    2: "Người xem xét",
    3: "Người ký",
    4: "Văn thư / Ban hành",
    "0": "Người tạo hợp đồng",
    "1": "Người điều phối",
    "2": "Người xem xét",
    "3": "Người ký",
    "4": "Văn thư / Ban hành",
    "creator": "Người tạo hợp đồng",
    "coordinator": "Người điều phối",
    "reviewer": "Người xem xét",
    "signer": "Người ký",
    "clerk": "Văn thư / Ban hành",
}

# Mapping recipient status codes in BPMN flow:
# 0 = Chưa xử lý, 1 = Đang xử lý (bước hiện tại), 2 = Đã hoàn tất bước xử lý/ký
RECIPIENT_STATUS_MAPPING = {
    0: "Chưa xử lý (Đang chờ)",
    1: "Đang xử lý",
    2: "Đã hoàn thành",
    3: "Từ chối",
    "0": "Chờ xử lý (Chưa đến lượt)",
    "1": "Đang xử lý",
    "2": "Đã hoàn thành",
    "3": "Từ chối",
    "pending": "Chờ xử lý",
    "processing": "Đang xử lý",
    "completed": "Đã hoàn thành",
    "rejected": "Từ chối",
    "cancelled": "Đã hủy",
}

# Mapping overall contractStatus codes
CONTRACT_STATUS_MAPPING = {
    0: "Nháp",
    10: "Đã tạo",
    20: "Đang xử lý",
    30: "Đã ký hoàn thành",
    40: "Đã thanh lý",
    31: "Từ chối",
    32: "Đã hủy",
    1: "Sắp hết hạn",
    2: "Hết hạn",
    35: "Scan",
    "processing": "Đang xử lý",
    "completed": "Đã ký hoàn thành",
    "cancelled": "Đã hủy",
    "rejected": "Từ chối",
}

PARTICIPANT_TYPE_MAPPING = {
    1: "Tổ chức tạo / Bên A",
    2: "Đối tác / Khách hàng / Bên tham gia",
    3: "Cá nhân / Bên tham gia",
}


def _ensure_service_prefix(url: Optional[str]) -> str:
    """Ensure econtractdev URL always includes /service/api/ prefix."""
    if not url:
        return ""
    url = url.strip().rstrip("/")
    if "econtractdev.mobifone.ai/api/" in url:
        url = url.replace(
            "econtractdev.mobifone.ai/api/",
            "econtractdev.mobifone.ai/service/api/",
        )
    return url


def _resolve_role(raw_role) -> str:
    if raw_role is None:
        return "Không rõ"
    if raw_role in ROLE_MAPPING:
        return ROLE_MAPPING[raw_role]
    try:
        return ROLE_MAPPING.get(int(raw_role), str(raw_role))
    except (ValueError, TypeError):
        return ROLE_MAPPING.get(str(raw_role).lower().strip(), str(raw_role))


def _resolve_recipient_status(raw_status) -> str:
    if raw_status is None:
        return "Không rõ"
    if raw_status in RECIPIENT_STATUS_MAPPING:
        return RECIPIENT_STATUS_MAPPING[raw_status]
    try:
        return RECIPIENT_STATUS_MAPPING.get(int(raw_status), str(raw_status))
    except (ValueError, TypeError):
        return RECIPIENT_STATUS_MAPPING.get(
            str(raw_status).lower().strip(), str(raw_status)
        )


def _resolve_contract_status(raw_status) -> str:
    if raw_status is None:
        return "Không rõ"
    if raw_status in CONTRACT_STATUS_MAPPING:
        return CONTRACT_STATUS_MAPPING[raw_status]
    try:
        return CONTRACT_STATUS_MAPPING.get(int(raw_status), str(raw_status))
    except (ValueError, TypeError):
        return CONTRACT_STATUS_MAPPING.get(
            str(raw_status).lower().strip(), str(raw_status)
        )


def _format_sign_types(sign_type_val) -> str:
    """Extract sign type names from list of dicts or dict or str."""
    if not sign_type_val:
        return ""
    if isinstance(sign_type_val, list):
        names = [
            st.get("name", str(st)) if isinstance(st, dict) else str(st)
            for st in sign_type_val
            if st
        ]
        return ", ".join(n for n in names if n)
    if isinstance(sign_type_val, dict):
        return sign_type_val.get("name", str(sign_type_val))
    return str(sign_type_val)


def _resolve_contract_id_from_uid_or_keyword(
    token: str, identifier: str, org_id: Optional[str] = None
) -> tuple[Optional[str], Optional[dict]]:
    """If caller passes contract_uid (e.g. 'eKoIiVTL', 'jljObIXy') or contract_no/keyword
    instead of numeric contractId, automatically look up the numeric contract ID.
    Returns (numeric_contract_id, matched_contract_metadata).
    """
    clean_id = str(identifier).strip()
    if clean_id.isdigit():
        return clean_id, None

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    # 1. Search in Created contracts (URL_GET_CONTRACT_CREATED)
    created_url = _ensure_service_prefix(os.getenv("URL_GET_CONTRACT_CREATED"))
    if created_url:
        try:
            resp = requests.get(
                created_url,
                headers=headers,
                params={
                    "page": 0,
                    "size": 20,
                    "keyword": clean_id,
                    "contract_no": "",
                    "from_date": "",
                    "to_date": "",
                    "status": -1,
                    "handler_name": "",
                },
                timeout=10,
            )
            if resp.status_code == 200:
                entities = resp.json().get("entities", [])
                # Exact match on contract_uid or contract_no or code first
                for item in entities:
                    if (
                        str(item.get("contract_uid", "")).lower() == clean_id.lower()
                        or str(item.get("contract_no", "")).lower() == clean_id.lower()
                        or str(item.get("code", "")).lower() == clean_id.lower()
                    ):
                        if item.get("id") is not None:
                            return str(item["id"]), item
                # Fallback if single result
                if len(entities) == 1 and entities[0].get("id") is not None:
                    return str(entities[0]["id"]), entities[0]
        except requests.RequestException as e:
            logger.warning("Created contract lookup for '%s' failed: %s", clean_id, e)

    # 2. Search in Received contracts (URL_GET_CONTRACT_RECIEVED)
    received_url = _ensure_service_prefix(os.getenv("URL_GET_CONTRACT_RECIEVED"))
    if received_url:
        try:
            resp = requests.get(
                received_url,
                headers=headers,
                params={
                    "page": 0,
                    "size": 20,
                    "keyword": clean_id,
                    "contract_no": "",
                    "from_date": "",
                    "to_date": "",
                    "contractStatus": -1,
                    "status": -1,
                    "name_or_email_customer": "",
                    "organization_id": org_id or 0,
                },
                timeout=10,
            )
            if resp.status_code == 200:
                entities = resp.json().get("entities", [])
                for item in entities:
                    contract_obj = item.get("participant", {}).get("contract", {}) or {}
                    c_id = contract_obj.get("id") or item.get("contract_id")
                    c_uid = contract_obj.get("contract_uid") or item.get("contract_uid", "")
                    c_no = contract_obj.get("contract_no", "")
                    c_code = contract_obj.get("code", "")
                    if c_id is not None and (
                        str(c_uid).lower() == clean_id.lower()
                        or str(c_no).lower() == clean_id.lower()
                        or str(c_code).lower() == clean_id.lower()
                    ):
                        return str(c_id), contract_obj
                if len(entities) == 1:
                    contract_obj = entities[0].get("participant", {}).get("contract", {}) or {}
                    c_id = contract_obj.get("id") or entities[0].get("contract_id")
                    if c_id is not None:
                        return str(c_id), contract_obj
        except requests.RequestException as e:
            logger.warning("Received contract lookup for '%s' failed: %s", clean_id, e)

    return None, None


def process_signing_progress_data(
    raw_json: dict,
    contract_id: str,
    contract_meta: Optional[dict] = None,
) -> str:
    """Parse the DEV bpmn-flow API response according to PTPM specification."""
    if isinstance(raw_json, dict) and isinstance(raw_json.get("data"), dict):
        raw_json = raw_json["data"]

    recipients = raw_json.get("recipients") or raw_json.get("entities") or []
    created_by = raw_json.get("createdBy") or {}
    created_at = raw_json.get("createdAt") or ""
    reason_cancel = raw_json.get("reasonCancel")
    cancel_date = raw_json.get("cancelDate")
    contract_status_raw = raw_json.get("contractStatus", raw_json.get("status"))

    if not recipients and contract_status_raw is None:
        return f"Không tìm thấy thông tin tiến độ ký kết cho hợp đồng (ID: {contract_id})."

    # Separate active recipients vs historical recipients (recipientHistory == True)
    active_recipients = [
        r for r in recipients if not bool(r.get("recipientHistory", False))
    ]
    history_recipients = [
        r for r in recipients if bool(r.get("recipientHistory", False))
    ]

    # Count statuses on active recipients only (per PTPM note)
    completed_list = []
    processing_list = []
    waiting_list = []

    for r in active_recipients:
        st = r.get("status")
        if st in (2, "2", "completed", "signed", "done"):
            completed_list.append(r)
        elif st in (1, "1", "processing"):
            processing_list.append(r)
        else:
            waiting_list.append(r)

    result = f"📋 CHI TIẾT TIẾN ĐỘ KÝ KẾT & CÁC BÊN THAM GIA (ID hợp đồng: {contract_id})\n"

    if contract_meta:
        if contract_meta.get("name"):
            result += f"- Tên tài liệu: {contract_meta.get('name')}\n"
        if contract_meta.get("contract_no"):
            result += f"- Số hợp đồng: {contract_meta.get('contract_no')}\n"
        if contract_meta.get("contract_uid"):
            result += f"- UID hợp đồng: {contract_meta.get('contract_uid')}\n"

    if contract_status_raw is not None:
        result += f"- Trạng thái hợp đồng: {_resolve_contract_status(contract_status_raw)}\n"

    if created_by and isinstance(created_by, dict) and created_by.get("name"):
        result += f"- Người tạo hợp đồng: {created_by.get('name')}\n"
    if created_at:
        result += f"- Thời gian tạo: {created_at}\n"
    if reason_cancel:
        result += f"- Lý do hủy/từ chối: {reason_cancel} ({cancel_date or ''})\n"

    # Tóm tắt bước hiện tại (Ai đang xử lý?)
    if processing_list:
        current_handlers = [
            f"{r.get('name', 'Không rõ')} ({_resolve_role(r.get('role'))} - {r.get('participantName', 'Chưa rõ đơn vị')})"
            for r in processing_list
        ]
        result += f"- Người đang xử lý hiện tại: {', '.join(current_handlers)}\n"
    elif completed_list and not waiting_list:
        result += "- Bước hiện tại: Tất cả các bên đã hoàn tất xử lý/ký kết.\n"

    result += (
        f"- Tổng quan các bước trong luồng hiện tại: "
        f"{len(completed_list)} đã hoàn thành | "
        f"{len(processing_list)} đang xử lý | "
        f"{len(waiting_list)} chưa xử lý (đang chờ)\n"
    )

    # Group active recipients by participantName (Tổ chức / Đối tác / Khách hàng)
    grouped_parties: OrderedDict[str, list] = OrderedDict()
    for r in active_recipients:
        party_name = r.get("participantName") or "Đơn vị tham gia"
        p_type = r.get("participantType")
        p_type_label = PARTICIPANT_TYPE_MAPPING.get(p_type, "")
        party_key = f"{party_name} ({p_type_label})" if p_type_label else party_name
        grouped_parties.setdefault(party_key, []).append(r)

    result += "\n🏢 TIẾN ĐỘ THEO TỪNG BÊN THAM GIA (TỔ CHỨC / ĐỐI TÁC / KHÁCH HÀNG):\n"
    for party_title, members in grouped_parties.items():
        result += f"\n🔹 Bên tham gia: {party_title}\n"
        # Sort by ordering within each participant party
        members_sorted = sorted(members, key=lambda x: x.get("ordering") or 0)
        for m in members_sorted:
            m_name = m.get("name", m.get("fullName", "Không rõ"))
            m_email = m.get("email", "")
            m_phone = m.get("phone", "")
            m_role = _resolve_role(m.get("role"))
            m_status = _resolve_recipient_status(m.get("status"))
            m_order = m.get("ordering", "-")
            m_sign_at = m.get("sign_at") or m.get("action_date") or m.get("actionDate") or ""
            m_sign_type = _format_sign_types(m.get("signType", m.get("sign_type")))

            line = f"  • [Thứ tự trong bên: {m_order}] {m_name} — Vai trò: {m_role} — Trạng thái: **{m_status}**"
            if m_sign_at:
                line += f" (Thời điểm xử lý/ký: {m_sign_at})"
            if m_sign_type:
                line += f" | Loại ký: {m_sign_type}"
            if m_email:
                line += f" | Email: {m_email}"
            if m_phone:
                line += f" | SĐT: {m_phone}"
            result += line + "\n"

    if history_recipients:
        result += f"\n(Ghi chú: Có {len(history_recipients)} bản ghi lịch sử chuyển xử lý trước đó không tính vào bước active hiện tại.)\n"

    result += (
        f"\n- Link chi tiết: "
        f"https://econtractdev.mobifone.ai/main/form-contract/detail/{contract_id}\n"
    )
    return result


def get_signing_progress(
    token_authorization: str,
    contract_id: str,
    org_id: Optional[str] = None,
) -> str:
    """Call the bpmn-flow API and return a formatted progress summary."""
    base_url = _ensure_service_prefix(os.getenv("URL_GET_SIGNING_PROGRESS"))

    if not base_url:
        return "Lỗi: Không tìm thấy URL API tiến độ ký trong biến môi trường (URL_GET_SIGNING_PROGRESS)."

    # Automatically resolve UID / contract_no / keyword into numeric contract_id if needed
    resolved_id, contract_meta = _resolve_contract_id_from_uid_or_keyword(
        token=token_authorization,
        identifier=contract_id,
        org_id=org_id,
    )

    if not resolved_id:
        return (
            f"Không tìm thấy ID hợp đồng số nguyên tương ứng với mã '{contract_id}'. "
            f"Hãy dùng tool `search_created_contract_information` hoặc `search_received_contract_information` "
            f"để tìm hợp đồng trước và lấy trường `ID tài liệu` (số nguyên) truyền vào `get_signing_progress`."
        )

    url = f"{base_url}/{resolved_id}"
    headers = {
        "Authorization": f"Bearer {token_authorization}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    logger.info(
        "Signing progress URL: %s (input contract_id='%s' -> resolved_id='%s')",
        url,
        contract_id,
        resolved_id,
    )

    try:
        resp = requests.get(url, headers=headers, timeout=15)

        if resp.status_code == 204:
            return f"Không tìm thấy thông tin tiến độ ký cho hợp đồng {contract_id} (ID: {resolved_id})."

        if resp.status_code in (403, 404):
            return f"Hợp đồng {contract_id} (ID: {resolved_id}) không tồn tại hoặc bạn không có quyền truy cập."

        if resp.status_code != 200:
            logger.error("API Error %s: %s", resp.status_code, resp.text)
            return f"Lỗi: API tiến độ ký trả về mã {resp.status_code}."

        return process_signing_progress_data(resp.json(), resolved_id, contract_meta)

    except requests.RequestException as e:
        logger.error("Request failed: %s", str(e))
        return "Lỗi: Đã xảy ra sự cố kết nối khi gọi API tiến độ ký."


@tool("get_signing_progress")
def get_signing_progress_tool(
    runtime: ToolRuntime[ContextT, ThreadState],
    contract_id: str,
) -> str:
    """Lấy chi tiết tiến độ ký kết, danh sách các bên tham gia (tổ chức/khách hàng/đối tác) và người đang xử lý của một hợp đồng.

    Sử dụng tool này khi người dùng muốn biết:
    - Tiến độ ký kết của hợp đồng (ai đã ký, ai đang xử lý, ai chưa xử lý).
    - Thông tin các bên tham gia (Bên A, Bên B, khách hàng, nhà cung cấp, đối tác) trong luồng ký của hợp đồng.

    Args:
        contract_id: ID số nguyên của hợp đồng (`ID tài liệu`, ví dụ: '1234') HOẶC Mã `UID hợp đồng` (ví dụ: 'eKoIiVTL', 'WNgSyZWK', 'jljObIXy'). Nếu truyền UID hợp đồng, hệ thống sẽ tự động tra cứu sang ID số nguyên.
    """
    config = runtime.config.get("configurable", {})
    token_authorization = config.get("token_authorization")
    org_id = config.get("org_id")

    if not token_authorization:
        return "Lỗi: Không tìm thấy token xác thực."

    if not contract_id or not str(contract_id).strip():
        return "Lỗi: Vui lòng cung cấp ID hợp đồng hoặc UID hợp đồng."

    return get_signing_progress(
        token_authorization=token_authorization,
        contract_id=str(contract_id).strip(),
        org_id=org_id,
    )