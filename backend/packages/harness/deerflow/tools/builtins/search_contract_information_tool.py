import logging
import os
import requests
from typing import Optional
from langchain.tools import ToolRuntime, tool
from langgraph.typing import ContextT
from deerflow.agents.thread_state import ThreadState

logger = logging.getLogger(__name__)

FIELD_MAPPING_CONTRACT_CREATED = {
    "id": "ID tài liệu",
    "name": "Tên tài liệu",
    "code": "Mã tài liệu",
    "contract_no": "Số hợp đồng",
    "sign_time": "Thời gian hết hạn ký",
    "type_id": "Loại tài liệu",
    "status": "Trạng thái",
    "organization_id": "ID tổ chức",
    "created_at": "Ngày tạo",
    "contract_uid": "UID hợp đồng",
    "name_user_create": "Người tạo",
    "organization_create_contract": "Tổ chức tạo",
    "is_attached_files": "Có file đính kèm",
}

FIELD_MAPPING_CONTRACT_RECEIVED = {
    "id": "ID bản ghi",
    "name": "Tên người xử lý",
    "email": "Email",
    "phone": "Số điện thoại",
    "role": "Vai trò",
    "ordering": "Thứ tự",
    "status": "Trạng thái xử lý",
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


def process_contract_data(raw_json: dict) -> str:
    contracts = raw_json.get("entities", [])

    if not contracts:
        return "Không tìm thấy tài liệu nào."

    result_str = ""
    for idx, item in enumerate(contracts, start=1):
        result_str += f"\n[Tài liệu {idx}]\n"
        for key, value in item.items():
            if isinstance(value, (dict, list)):
                continue
            field_name = FIELD_MAPPING_CONTRACT_CREATED.get(key, key)
            if key == "status":
                try:
                    value = STATUS_MAPPING.get(int(value), value)
                except (ValueError, TypeError):
                    pass
            result_str += f"- {field_name}: {value}\n"
        
        if "id" in item:
            result_str += f"- Link chi tiết: https://econtractdev.mobifone.ai/main/form-contract/detail/{item['id']}\n"

    return result_str


def process_received_contract_data(raw_json: dict) -> str:
    contracts = raw_json.get("entities", [])

    if not contracts:
        return "Không tìm thấy tài liệu nào."

    result_str = ""
    for idx, item in enumerate(contracts, start=1):
        result_str += f"\n[Tài liệu đã nhận {idx}]\n"
        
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
        
        if "sign_type" in item:
            sign_types = [st.get("name") for st in item["sign_type"] if isinstance(st, dict) and "name" in st]
            if sign_types:
                result_str += f"- Loại ký: {', '.join(sign_types)}\n"
                
        participant = item.get("participant", {})
        contract = participant.get("contract", {})
        contract_id = None
        if contract:
            contract_id = contract.get("id")
            for key, value in contract.items():
                if isinstance(value, (dict, list)):
                    continue
                field_name = FIELD_MAPPING_CONTRACT_CREATED.get(key, key)
                if key == "status":
                    try:
                        value = STATUS_MAPPING.get(int(value), value)
                    except (ValueError, TypeError):
                        pass
                result_str += f"- {field_name}: {value}\n"

        if not contract_id:
            contract_id = item.get("contract_uid")
            
        if contract_id:
            result_str += f"- Link chi tiết: https://econtractdev.mobifone.ai/main/form-contract/detail/{contract_id}\n"
                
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
    
    url = os.getenv("URL_GET_CONTRACT_CREATED")

    params = {
        "page": page,
        "size": size,
        "keyword": keyword,
        "contract_no": contract_no,
        "from_date": from_date,
        "to_date": to_date,
        "status": status,
        "handler_name": handler_name,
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
    
    url = os.getenv("URL_GET_CONTRACT_RECIEVED")

    params = {
        "page": page,
        "size": size,
        "keyword": keyword,
        "contract_no": contract_no,
        "from_date": from_date,
        "to_date": to_date,
        "contractStatus": contractStatus,
        "status": status,
        "name_or_email_customer": name_or_email_customer,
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
    """
    Tìm kiếm tài liệu/hợp đồng đã tạo.

    Args:
        keyword: Tên hoặc mã tài liệu.
        contract_no: Số hợp đồng.
        from_date: Ngày tạo từ (yyyy-MM-dd).
        to_date: Ngày tạo đến (yyyy-MM-dd).
        status: Trạng thái tài liệu.
        handler_name: Tên người xử lý.
        page: Trang hiện tại.
        size: Số bản ghi/trang.
    """

    config = runtime.config.get("configurable", {})
    token_authorization = config.get("token_authorization")

    if not token_authorization:
        return "Lỗi: Không tìm thấy token xác thực."

    return get_contract_created(
        token_authorization=token_authorization,
        keyword=keyword,
        contract_no=contract_no,
        from_date=from_date,
        to_date=to_date,
        status=status,
        handler_name=handler_name,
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
    """
    Tìm kiếm tài liệu/hợp đồng đã nhận.

    Args:
        keyword: Tên hoặc mã tài liệu.
        contract_no: Số hợp đồng.
        from_date: Ngày tạo từ (yyyy-MM-dd).
        to_date: Ngày tạo đến (yyyy-MM-dd).
        contractStatus: Trạng thái tổng thể của hợp đồng.
        status: Trạng thái xử lý của chính người nhận/người ký.
        name_or_email_customer: Tên hoặc email người tạo tài liệu.
        organization_id: ID tổ chức của người tạo tài liệu.
        page: Trang hiện tại.
        size: Số bản ghi/trang.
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
        keyword=keyword,
        contract_no=contract_no,
        from_date=from_date,
        to_date=to_date,
        contractStatus=contractStatus,
        status=status,
        name_or_email_customer=name_or_email_customer,
        organization_id=organization_id,
        page=page,
        size=size,
    )
