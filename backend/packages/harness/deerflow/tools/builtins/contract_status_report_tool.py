import json
import logging
import os
import requests
from datetime import datetime

from langchain.tools import ToolRuntime, tool
from langgraph.typing import ContextT

from deerflow.agents.thread_state import ThreadState
logger = logging.getLogger(__name__)


@tool("contract_status_report")
async def contract_status_report(start_date: str, end_date: str, runtime: ToolRuntime[ContextT, ThreadState]) -> str:
    """Generate a statistical report on contract quantities by status.
    
    Use this tool whenever the user asks to view, create, or generate a contract status report.
    
    Args:
        start_date: Start date for the report in dd/mm/yyyy format (e.g., 01/06/2026).
        end_date: End date for the report in dd/mm/yyyy format (e.g., 30/06/2026).
    """
    # Validate and format dates to match API requirements
    try:
        start_date_formatted = datetime.strptime(start_date, "%d/%m/%Y").strftime("%Y-%m-%d")
        end_date_formatted = datetime.strptime(end_date, "%d/%m/%Y").strftime("%Y-%m-%d")
    except ValueError:
        try:
            start_date_formatted = datetime.strptime(start_date, "%Y-%m-%d").strftime("%Y-%m-%d")
            end_date_formatted = datetime.strptime(end_date, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            return "Lỗi: Định dạng ngày tháng không hợp lệ. Vui lòng sử dụng định dạng dd/mm/yyyy."
    org_id = runtime.config.get("configurable", {}).get("org_id", None)
    token_authorization = runtime.config.get("configurable", {}).get("token_authorization", None)

    api_endpoint = os.getenv("URL_CONTRACT_STATUS_REPORT")

    if not api_endpoint:
        return "Lỗi: Không tìm thấy URL API báo cáo trạng thái hợp đồng trong biến môi trường."

    url = f"{api_endpoint}/{org_id}"

    params = {
        "from_date": start_date_formatted,
        "to_date": end_date_formatted,
        "status": -1,
        "fetch_child_data": "true"
    }

    logger.info("Params: %s", params)
    logger.info("URL: %s", url)

    headers = {
        "Authorization": f"Bearer {token_authorization}",
        "Content-Type": "application/json"
    }

    response = requests.get(
        url,
        headers=headers,
        params=params,
        timeout=30
    )

    if response.status_code == 200:
        logger.info("Response: %s", response.json())
        return json.dumps(response.json(), ensure_ascii=False)
    else:
        return f"Lỗi: API báo cáo trạng thái hợp đồng trả về mã trạng thái {response.status_code}."
    

    

    

