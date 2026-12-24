"""Tool for searching customers/users within an eContract organisation.

Used primarily by the DOCX signer recognition feature (TN3) to match
names extracted from contract documents with actual system users.
"""

import logging
import os
import requests
from typing import Optional

from langchain.tools import ToolRuntime, tool
from langgraph.typing import ContextT

from deerflow.agents.thread_state import ThreadState
from deerflow.tools.builtins.econtract_urls import resolve_econtract_api_url

logger = logging.getLogger(__name__)


def _search_customers(
    token: str, org_id: str, keyword: str = ""
) -> str:
    """GET /api/v1/customers/search"""
    url = resolve_econtract_api_url("URL_SEARCH_CUSTOMERS")
    if not url:
        return "Lỗi: Không tìm thấy URL_SEARCH_CUSTOMERS trong biến môi trường."

    params = {"org_id": org_id}
    if keyword:
        params["keyword"] = keyword

    logger.info("Customer search URL: %s | params: %s", url, params)

    try:
        resp = requests.get(url, headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }, params=params, timeout=15)

        if resp.status_code != 200:
            logger.error("API Error %s: %s", resp.status_code, resp.text)
            return f"Lỗi: API trả về mã {resp.status_code}."

        data = resp.json()
        customers = (
            data if isinstance(data, list)
            else data.get("data", data.get("entities", []))
        )

        if not customers:
            if keyword:
                return f"Không tìm thấy người dùng nào khớp với '{keyword}'."
            return "Không tìm thấy người dùng nào trong tổ chức."

        result = f"👥 Kết quả tìm kiếm người dùng"
        if keyword:
            result += f" (từ khóa: '{keyword}')"
        result += ":\n"

        for idx, c in enumerate(customers, start=1):
            name = c.get("name", c.get("fullName", "Không rõ"))
            email = c.get("email", "")
            phone = c.get("phone", "")
            role = c.get("role", c.get("position", ""))
            status = c.get("status", "")

            result += f"\n{idx}. {name}\n"
            if email:
                result += f"   Email: {email}\n"
            if phone:
                result += f"   SĐT: {phone}\n"
            if role:
                result += f"   Vai trò: {role}\n"
            if status:
                result += f"   Trạng thái: {status}\n"

        return result

    except requests.RequestException as e:
        logger.error("Request failed: %s", str(e))
        return "Lỗi: Đã xảy ra sự cố kết nối khi tìm kiếm người dùng."


@tool("search_customers")
def search_customers(
    runtime: ToolRuntime[ContextT, ThreadState],
    keyword: Optional[str] = "",
) -> str:
    """Tìm kiếm người dùng/nhân sự trong tổ chức trên hệ thống eContract.

    Sử dụng tool này để tìm kiếm thông tin người dùng (tên, email, SĐT)
    trong tổ chức, đặc biệt để matching tên nhận diện từ file DOCX
    với user thực tế trong hệ thống.

    Args:
        keyword: Từ khóa tìm kiếm (tên, email hoặc SĐT).
    """
    config = runtime.config.get("configurable", {})
    token = config.get("token_authorization")
    org_id = config.get("org_id")

    if not token:
        return "Lỗi: Không tìm thấy token xác thực."
    if not org_id:
        return "Lỗi: Không tìm thấy ID tổ chức."

    return _search_customers(token, org_id=str(org_id), keyword=keyword or "")
