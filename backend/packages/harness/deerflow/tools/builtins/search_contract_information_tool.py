import logging
import os
import requests
from datetime import datetime
from typing import Optional
from langchain.tools import ToolRuntime, tool
from langgraph.typing import ContextT
from deerflow.agents.thread_state import ThreadState

logger = logging.getLogger(__name__)

FIELD_MAPPING_CONTRACT_CREATED = {
    "id": "ID tài liệu (contract_id)",
    "contract_id": "ID tài liệu (contract_id)",
    "name": "Tên tài liệu",
    "document_name": "Tên tài liệu",
    "code": "Mã tài liệu",
    "document_code": "Mã tài liệu",
    "contract_no": "Số hợp đồng",
    "document_no": "Số hợp đồng",
    "sign_time": "Thời gian hết hạn ký",
    "type_id": "Loại tài liệu",
    "type_name": "Tên loại tài liệu",
    "status": "Trạng thái",
    "organization_id": "ID tổ chức",
    "created_at": "Ngày tạo",
    "contract_uid": "UID hợp đồng",
    "name_user_create": "Người tạo",
    "organization_create_contract": "Tổ chức tạo",
    "is_attached_files": "Có file đính kèm",
}

FIELD_MAPPING_CONTRACT_RECEIVED = {
    "id": "ID bản ghi người nhận",
    "name": "Tên người xử lý",
    "email": "Email người xử lý",
    "phone": "Số điện thoại",
    "role": "Vai trò",
    "ordering": "Thứ tự",
    "status": "Trạng thái xử lý của người nhận",
    "is_attached_files": "Có file đính kèm",
    "contract_uid": "UID hợp đồng",
}

STATUS_MAPPING = {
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


def _normalize_date(date_str: Optional[str]) -> str:
    """Accept both dd/MM/yyyy and yyyy-MM-dd and normalize to yyyy-MM-dd for API."""
    if not date_str or not str(date_str).strip():
        return ""
    s = str(date_str).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return s


def process_contract_data(raw_json: dict) -> str:
    contracts = raw_json.get("entities", [])
    total_elements = raw_json.get("total_elements", raw_json.get("totalElements", len(contracts)))
    total_pages = raw_json.get("total_pages", raw_json.get("totalPages", 1))

    if not contracts:
        return "Không tìm thấy tài liệu nào (Tổng số hợp đồng thỏa mãn điều kiện: 0)."

    if total_elements > len(contracts):
        result_str = (
            f"📊 KẾT QUẢ THỐNG KÊ & TÌM KIẾM:\n"
            f"- TỔNG SỐ HỢP ĐỒNG / TÀI LIỆU THỎA MÃN ĐIỀU KIỆN (total_elements): **{total_elements}** hợp đồng (Tổng cộng {total_pages} trang).\n"
            f"- Lưu ý phân trang: Bảng dữ liệu dưới đây chỉ hiển thị **{len(contracts)}** hợp đồng mới nhất của Trang 1/{total_pages} (KHÔNG PHẢI toàn bộ chỉ có {len(contracts)} hợp đồng).\n"
        )
    else:
        result_str = (
            f"📊 KẾT QUẢ THỐNG KÊ & TÌM KIẾM:\n"
            f"- TỔNG SỐ HỢP ĐỒNG / TÀI LIỆU THỎA MÃN ĐIỀU KIỆN (total_elements): **{total_elements}** hợp đồng.\n"
        )

    for idx, item in enumerate(contracts, start=1):
        result_str += f"\n[Tài liệu {idx}]\n"
        # Luôn in Tên tài liệu và Trạng thái lên đầu tiên để AI không bao giờ bỏ sót
        doc_name = item.get("name") or item.get("document_name") or "Không rõ tên"
        raw_status = item.get("status")
        try:
            status_label = STATUS_MAPPING.get(int(raw_status), raw_status)
        except (ValueError, TypeError):
            status_label = raw_status
        result_str += f"- Tên tài liệu: {doc_name}\n"
        result_str += f"- Trạng thái: {status_label}\n"

        for key, value in item.items():
            if key in ("name", "document_name", "status") or isinstance(value, (dict, list)):
                continue
            field_name = FIELD_MAPPING_CONTRACT_CREATED.get(key, key)
            result_str += f"- {field_name}: {value}\n"

        doc_id = item.get("id") or item.get("contract_id")
        if doc_id and "detail_url" not in item:
            result_str += f"- Link chi tiết: https://econtractdev.mobifone.ai/main/form-contract/detail/{doc_id}\n"

    result_str += (
        "\n⚠️ CHỈ DẪN HIỂN THỊ BẮT BUỘC CHO AGENT (THEO KỊCH BẢN NGHIỆM THU):\n"
        f"- QUY TẮC BÁO CÁO TỔNG SỐ LƯỢNG (BẮT BUỘC): Tổng số hợp đồng thỏa mãn điều kiện trên hệ thống là **{total_elements} hợp đồng**. "
        f"Khi trả lời người dùng về số lượng hợp đồng, BẮT BUỘC phải nói chính xác là có tổng cộng **{total_elements} hợp đồng** "
        f"(TUYỆT ĐỐI KHÔNG trả lời tổng số là {len(contracts)} khi tổng số thực tế là {total_elements}, vì {len(contracts)} chỉ là kích thước hiển thị của 1 trang phân trang). "
        + (
            f"Hãy dẫn nhập trước bảng bằng câu: 'Có tổng cộng **{total_elements}** hợp đồng thỏa mãn điều kiện. Dưới đây là danh sách {len(contracts)} hợp đồng mới nhất (Trang 1/{total_pages}):'\n"
            if total_elements > len(contracts)
            else ""
        )
        + "- Nếu chỉ có 1 tài liệu: Trả lời rõ **Tên tài liệu** và **Trạng thái** của tài liệu đó, kèm các thông tin chi tiết (Số hợp đồng, UID hợp đồng, Ngày tạo, Thời gian hết hạn ký, Link chi tiết).\n"
        "- Nếu có nhiều hơn 1 tài liệu: Hiển thị bảng danh sách tài liệu, trong đó **BẮT BUỘC PHẢI CÓ cột `Tên tài liệu` và cột `Trạng thái`** (Thứ tự cột chuẩn: `| STT | Tên tài liệu | Số hợp đồng | Trạng thái | Ngày tạo | UID hợp đồng | Link chi tiết |`).\n"
        "- Nếu người dùng muốn xem **tiến độ ký kết** hoặc **thông tin đối tác/các bên ký**: Hãy lấy giá trị `ID tài liệu (contract_id)` (số nguyên) của hợp đồng đó truyền vào tool `get_signing_progress`."
    )
    return result_str


def process_received_contract_data(raw_json: dict) -> str:
    contracts = raw_json.get("entities", [])
    total_elements = raw_json.get("total_elements", raw_json.get("totalElements", len(contracts)))
    total_pages = raw_json.get("total_pages", raw_json.get("totalPages", 1))

    if not contracts:
        return "Không tìm thấy tài liệu đã nhận nào (Tổng số hợp đồng thỏa mãn điều kiện: 0)."

    if total_elements > len(contracts):
        result_str = (
            f"📥 KẾT QUẢ THỐNG KÊ & TÌM KIẾM TÀI LIỆU ĐÃ NHẬN:\n"
            f"- TỔNG SỐ TÀI LIỆU ĐÃ NHẬN THỎA MÃN ĐIỀU KIỆN (total_elements): **{total_elements}** tài liệu (Tổng cộng {total_pages} trang).\n"
            f"- Lưu ý phân trang: Bảng dữ liệu dưới đây chỉ hiển thị **{len(contracts)}** tài liệu mới nhất của Trang 1/{total_pages} (KHÔNG PHẢI toàn bộ chỉ có {len(contracts)} tài liệu).\n"
        )
    else:
        result_str = (
            f"📥 KẾT QUẢ THỐNG KÊ & TÌM KIẾM TÀI LIỆU ĐÃ NHẬN:\n"
            f"- TỔNG SỐ TÀI LIỆU ĐÃ NHẬN THỎA MÃN ĐIỀU KIỆN (total_elements): **{total_elements}** tài liệu.\n"
        )

    for idx, item in enumerate(contracts, start=1):
        result_str += f"\n[Tài liệu đã nhận {idx}]\n"

        participant = item.get("participant", {}) or {}
        contract = participant.get("contract", {}) or {}
        contract_id = contract.get("id") or item.get("contract_id")
        doc_name = contract.get("name") or item.get("contract_name") or item.get("document_name", "")

        if contract_id is not None:
            result_str += f"- ID tài liệu (contract_id dùng để tra cứu tiến độ ký): {contract_id}\n"
        if doc_name:
            result_str += f"- Tên tài liệu: {doc_name}\n"

        # Thông tin hợp đồng gốc bên trong participant.contract
        if contract:
            for key, value in contract.items():
                if key in ("id", "name") or isinstance(value, (dict, list)):
                    continue
                field_name = FIELD_MAPPING_CONTRACT_CREATED.get(key, key)
                if key == "status":
                    try:
                        value = STATUS_MAPPING.get(int(value), value)
                    except (ValueError, TypeError):
                        pass
                result_str += f"- {field_name}: {value}\n"

        # Thông tin người nhận / xử lý
        for key, value in item.items():
            if isinstance(value, (dict, list)):
                continue
            field_name = FIELD_MAPPING_CONTRACT_RECEIVED.get(key, key)
            if key == "status":
                try:
                    value = STATUS_MAPPING.get(int(value), value)
                except (ValueError, TypeError):
                    pass
            result_str += f"- {field_name}: {value}\n"

        if "sign_type" in item and isinstance(item["sign_type"], list):
            sign_types = [
                st.get("name")
                for st in item["sign_type"]
                if isinstance(st, dict) and "name" in st
            ]
            if sign_types:
                result_str += f"- Loại ký: {', '.join(sign_types)}\n"

        if participant.get("name"):
            result_str += f"- Đơn vị/Đối tác tham gia: {participant.get('name')}\n"

        link_id = contract_id if contract_id is not None else item.get("contract_uid")
        if link_id:
            result_str += f"- Link chi tiết: https://econtractdev.mobifone.ai/main/form-contract/detail/{link_id}\n"

    result_str += (
        "\n⚠️ CHỈ DẪN HIỂN THỊ BẮT BUỘC CHO AGENT:\n"
        f"- QUY TẮC BÁO CÁO TỔNG SỐ LƯỢNG (BẮT BUỘC): Tổng số tài liệu đã nhận thỏa mãn điều kiện là **{total_elements} tài liệu**. "
        f"Khi trả lời người dùng về số lượng, BẮT BUỘC phải báo chính xác **{total_elements}** (tuyệt đối KHÔNG báo là {len(contracts)} khi tổng số thực tế là {total_elements}).\n"
        "- Luôn hiển thị rõ **Tên tài liệu** và **Trạng thái** của tài liệu (nếu >1 tài liệu, bảng kết quả BẮT BUỘC có cột `Tên tài liệu` và `Trạng thái`).\n"
        "- Khi cần gọi `get_signing_progress` để xem chi tiết tiến độ ký kết của tài liệu nào, hãy truyền `ID tài liệu (contract_id)` (hoặc `UID hợp đồng`) của tài liệu đó."
    )
    return result_str


def get_contract_created(
    token_authorization: str,
    keyword: Optional[str] = "",
    contract_no: Optional[str] = "",
    from_date: Optional[str] = "",
    to_date: Optional[str] = "",
    status: Optional[int] = -1,
    handler_name: Optional[str] = "",
    page: int = 0,
    size: int = 10,
) -> str:
    url = _ensure_service_prefix(os.getenv("URL_GET_CONTRACT_CREATED"))
    if not url:
        return "Lỗi: Không tìm thấy biến môi trường URL_GET_CONTRACT_CREATED."

    params = {
        "page": page,
        "size": size,
        "keyword": keyword or "",
        "contract_no": contract_no or "",
        "from_date": _normalize_date(from_date),
        "to_date": _normalize_date(to_date),
        "status": status if status is not None else -1,
        "handler_name": handler_name or "",
    }

    headers = {
        "Authorization": f"Bearer {token_authorization}",
        "Content-Type": "application/json",
    }

    logger.info(f"params created contract: {params}")
    logger.info(f"url created contract: {url}")

    try:
        resp = requests.get(
            url,
            headers=headers,
            params=params,
            timeout=15,
        )

        if resp.status_code == 204:
            return "Không tìm thấy tài liệu nào."

        if resp.status_code != 200:
            logger.error(f"API Error {resp.status_code}: {resp.text}")
            return "Lỗi: Không lấy được danh sách tài liệu."

        return process_contract_data(resp.json())

    except requests.RequestException as e:
        logger.error(f"Request failed: {str(e)}")
        return "Lỗi: Đã xảy ra sự cố kết nối khi gọi API."


def get_contract_received(
    token_authorization: str,
    keyword: Optional[str] = "",
    contract_no: Optional[str] = "",
    from_date: Optional[str] = "",
    to_date: Optional[str] = "",
    contractStatus: Optional[int] = -1,
    status: Optional[int] = -1,
    name_or_email_customer: Optional[str] = "",
    organization_id: Optional[int] = 0,
    page: int = 0,
    size: int = 10,
) -> str:
    url = _ensure_service_prefix(os.getenv("URL_GET_CONTRACT_RECIEVED"))
    if not url:
        return "Lỗi: Không tìm thấy biến môi trường URL_GET_CONTRACT_RECIEVED."

    params = {
        "page": page,
        "size": size,
        "keyword": keyword or "",
        "contract_no": contract_no or "",
        "from_date": _normalize_date(from_date),
        "to_date": _normalize_date(to_date),
        "contractStatus": contractStatus if contractStatus is not None else -1,
        "status": status if status is not None else -1,
        "name_or_email_customer": name_or_email_customer or "",
        "organization_id": organization_id,
    }

    headers = {
        "Authorization": f"Bearer {token_authorization}",
        "Content-Type": "application/json",
    }

    logger.info(f"params received contract: {params}")
    logger.info(f"url received contract: {url}")

    try:
        resp = requests.get(
            url,
            headers=headers,
            params=params,
            timeout=15,
        )

        if resp.status_code == 204:
            return "Không tìm thấy tài liệu nào."

        if resp.status_code != 200:
            logger.error(f"API Error {resp.status_code}: {resp.text}")
            return "Lỗi: Không lấy được danh sách tài liệu."

        return process_received_contract_data(resp.json())

    except requests.RequestException as e:
        logger.error(f"Request failed: {str(e)}")
        return "Lỗi: Đã xảy ra sự cố kết nối khi gọi API."


DEFAULT_EXPORT_MAX_RECORDS = 2000


def _fetch_paginated_entities(
    *,
    env_var: str,
    token_authorization: str,
    base_params: dict,
    error_label: str,
    row_mapper=None,
    page_size: int = 100,
    max_records: Optional[int] = None,
) -> tuple[list[dict], int, Optional[str]]:
    """Generic auto-paginator for eContract paginated search APIs."""
    url = _ensure_service_prefix(os.getenv(env_var))
    if not url:
        return [], 0, f"Lỗi: Không tìm thấy biến môi trường {env_var}."

    limit = max_records if max_records is not None else int(
        os.getenv("EXCEL_EXPORT_MAX_RECORDS", str(DEFAULT_EXPORT_MAX_RECORDS))
    )
    headers = {
        "Authorization": f"Bearer {token_authorization}",
        "Content-Type": "application/json",
    }

    collected: list[dict] = []
    total_elements = 0
    page = 0

    try:
        while len(collected) < limit:
            req_size = min(page_size, limit - len(collected))
            params = {**base_params, "page": page, "size": req_size}
            resp = requests.get(url, headers=headers, params=params, timeout=20)
            if resp.status_code == 204:
                break
            if resp.status_code != 200:
                logger.error("API Error %s: %s", resp.status_code, resp.text)
                return [], 0, f"Lỗi: API {error_label} trả về mã {resp.status_code}."

            payload = resp.json() if resp.text else {}
            entities = payload.get("entities", [])
            if page == 0:
                total_elements = int(
                    payload.get("total_elements", payload.get("totalElements", len(entities))) or 0
                )
            if not entities:
                break

            collected.extend(row_mapper(item) for item in entities) if row_mapper else collected.extend(entities)
            total_pages = int(payload.get("total_pages", payload.get("totalPages", 1)) or 1)
            page += 1
            if page >= total_pages or len(entities) < req_size:
                break

        return collected[:limit], total_elements or len(collected), None
    except requests.RequestException as e:
        logger.error("Paginated %s request failed: %s", error_label, str(e))
        return [], 0, f"Lỗi: Đã xảy ra sự cố kết nối khi lấy {error_label}."


def _flatten_received_contract(item: dict) -> dict:
    participant = item.get("participant") or {}
    contract = participant.get("contract") or {}
    return {
        "name": contract.get("name") or item.get("contract_name") or item.get("document_name") or "",
        "contract_no": contract.get("contract_no") or contract.get("document_no") or "",
        "status": contract.get("status", item.get("status")),
        "created_at": contract.get("created_at") or "",
        "sign_time": contract.get("sign_time") or "",
        "name_user_create": contract.get("name_user_create") or item.get("name") or "",
        "contract_uid": contract.get("contract_uid") or item.get("contract_uid") or "",
    }


def fetch_all_created_contracts(
    token_authorization: str,
    keyword: Optional[str] = "",
    contract_no: Optional[str] = "",
    from_date: Optional[str] = "",
    to_date: Optional[str] = "",
    status: Optional[int] = -1,
    handler_name: Optional[str] = "",
    page_size: int = 100,
    max_records: Optional[int] = None,
) -> tuple[list[dict], int, Optional[str]]:
    """Auto-paginate created contracts for statistical Excel exports."""
    return _fetch_paginated_entities(
        env_var="URL_GET_CONTRACT_CREATED",
        token_authorization=token_authorization,
        error_label="danh sách hợp đồng đã tạo",
        base_params={
            "keyword": keyword or "",
            "contract_no": contract_no or "",
            "from_date": _normalize_date(from_date),
            "to_date": _normalize_date(to_date),
            "status": status if status is not None else -1,
            "handler_name": handler_name or "",
        },
        page_size=page_size,
        max_records=max_records,
    )


def fetch_all_received_contracts(
    token_authorization: str,
    organization_id: object,
    keyword: Optional[str] = "",
    contract_no: Optional[str] = "",
    from_date: Optional[str] = "",
    to_date: Optional[str] = "",
    contractStatus: Optional[int] = -1,
    status: Optional[int] = -1,
    name_or_email_customer: Optional[str] = "",
    page_size: int = 100,
    max_records: Optional[int] = None,
) -> tuple[list[dict], int, Optional[str]]:
    """Auto-paginate received contracts and flatten fields for Excel exports."""
    return _fetch_paginated_entities(
        env_var="URL_GET_CONTRACT_RECIEVED",
        token_authorization=token_authorization,
        error_label="danh sách hợp đồng đã nhận",
        base_params={
            "keyword": keyword or "",
            "contract_no": contract_no or "",
            "from_date": _normalize_date(from_date),
            "to_date": _normalize_date(to_date),
            "contractStatus": contractStatus if contractStatus is not None else -1,
            "status": status if status is not None else -1,
            "name_or_email_customer": name_or_email_customer or "",
            "organization_id": organization_id,
        },
        row_mapper=_flatten_received_contract,
        page_size=page_size,
        max_records=max_records,
    )


@tool("search_created_contract_information")
def search_created_contract_information(
    runtime: ToolRuntime[ContextT, ThreadState],
    keyword: Optional[str] = "",
    contract_no: Optional[str] = "",
    from_date: Optional[str] = "",
    to_date: Optional[str] = "",
    status: Optional[int] = -1,
    handler_name: Optional[str] = "",
    page: int = 0,
    size: int = 10,
) -> str:
    """Tìm kiếm danh sách tài liệu/hợp đồng đã tạo, đếm tổng số lượng theo điều kiện lọc và tra cứu trạng thái của tài liệu.

    BẮT BUỘC SỬ DỤNG TOOL NÀY KHI:
    - Người dùng yêu cầu đếm số lượng, xem/tra cứu trạng thái của tài liệu hoặc liệt kê danh sách hợp đồng theo:
      + Tên tài liệu hoặc mã UID tài liệu (`keyword`)
      + Số hợp đồng (`contract_no`)
      + Thời gian tạo tài liệu (`from_date`, `to_date` - ví dụ: 'các hợp đồng tạo trong tháng 10/2026' -> truyền `from_date='2026-10-01'`, `to_date='2026-10-31'`; 'trong quý III/2026' -> truyền `from_date='2026-07-01'`, `to_date='2026-09-30'`)
      + Trạng thái tài liệu (`status`: -1=Tất cả, 0=Nháp, 10=Đã tạo, 20=Đang xử lý, 30=Đã ký hoàn thành, 31=Từ chối, 32=Đã hủy, 40=Đã thanh lý, 1=Sắp hết hạn, 2=Hết hạn)
      + Tên người xử lý (`handler_name`)

    Quy tắc hiển thị kết quả:
    - Khi nêu tổng số lượng hợp đồng thỏa mãn điều kiện, BẮT BUỘC lấy theo đúng giá trị `total_elements` trong kết quả trả về (không lấy số dòng của trang đầu tiên).
    - Nếu tìm thấy 1 tài liệu: Trả lại Tên tài liệu, Trạng thái và thông tin chi tiết của tài liệu đó.
    - Nếu tìm thấy nhiều hơn 1 tài liệu: Hiển thị bảng danh sách tài liệu kèm cột `Tên tài liệu` và `Trạng thái`.

    Args:
        keyword: Tên tài liệu hoặc mã UID tài liệu (mặc định "").
        contract_no: Số hợp đồng (mặc định "").
        from_date: Ngày tạo từ, định dạng yyyy-MM-dd hoặc dd/MM/yyyy (mặc định "").
        to_date: Ngày tạo đến, định dạng yyyy-MM-dd hoặc dd/MM/yyyy (mặc định "").
        status: Mã trạng thái tài liệu (-1 là tất cả, 0: Nháp, 20: Đang xử lý, 30: Đã ký hoàn thành, 31: Từ chối, 32: Đã hủy, 2: Hết hạn).
        handler_name: Tên người xử lý (mặc định "").
        page: Trang hiện tại (mặc định 0).
        size: Số bản ghi mỗi trang (mặc định 10).
    """
    config = runtime.config.get("configurable", {})
    token_authorization = config.get("token_authorization")

    if not token_authorization:
        return "Lỗi: Không tìm thấy token xác thực."

    return get_contract_created(
        token_authorization=token_authorization,
        keyword=keyword or "",
        contract_no=contract_no or "",
        from_date=from_date or "",
        to_date=to_date or "",
        status=status if status is not None else -1,
        handler_name=handler_name or "",
        page=page,
        size=size,
    )


@tool("search_received_contract_information")
def search_received_contract_information(
    runtime: ToolRuntime[ContextT, ThreadState],
    keyword: Optional[str] = "",
    contract_no: Optional[str] = "",
    from_date: Optional[str] = "",
    to_date: Optional[str] = "",
    contractStatus: Optional[int] = -1,
    status: Optional[int] = -1,
    name_or_email_customer: Optional[str] = "",
    page: int = 0,
    size: int = 10,
) -> str:
    """Tìm kiếm danh sách tài liệu/hợp đồng đã nhận (hợp đồng gửi đến từ đối tác/khách hàng hoặc người dùng tham gia xử lý).

    Args:
        keyword: Tên hoặc mã UID tài liệu.
        contract_no: Số hợp đồng.
        from_date: Ngày tạo từ (yyyy-MM-dd hoặc dd/MM/yyyy).
        to_date: Ngày tạo đến (yyyy-MM-dd hoặc dd/MM/yyyy).
        contractStatus: Trạng thái tổng thể của hợp đồng (-1: tất cả, 20: Đang xử lý, 30: Đã ký hoàn thành...).
        status: Trạng thái xử lý của chính người nhận/người ký (-1: tất cả).
        name_or_email_customer: Tên hoặc email người tạo/khách hàng/đối tác.
        page: Trang hiện tại (mặc định 0).
        size: Số bản ghi/trang (mặc định 10).
    """
    config = runtime.config.get("configurable", {})
    token_authorization = config.get("token_authorization")
    organization_id = config.get("org_id")

    if not token_authorization:
        return "Lỗi: Không tìm thấy token xác thực."
    if not organization_id:
        return "Lỗi: Không tìm thấy tổ chức."

    return get_contract_received(
        token_authorization=token_authorization,
        keyword=keyword or "",
        contract_no=contract_no or "",
        from_date=from_date or "",
        to_date=to_date or "",
        contractStatus=contractStatus if contractStatus is not None else -1,
        status=status if status is not None else -1,
        name_or_email_customer=name_or_email_customer or "",
        organization_id=organization_id,
        page=page,
        size=size,
    )