import json
import logging
import os
import requests
from datetime import datetime, timedelta

from langchain.tools import ToolRuntime, tool
from langgraph.typing import ContextT

from deerflow.agents.thread_state import ThreadState

logger = logging.getLogger(__name__)

COUNTER_KEYS = (
    "processed",
    "processing",
    "prepare_expires",
    "waiting",
    "rejected",
    "canceled",
    "expired",
    "liquidated",
    "total",
)


def _parse_input_date(date_str: str) -> datetime:
    s = (date_str or "").strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"Invalid date format: {date_str}")


def _split_date_range(start_dt: datetime, end_dt: datetime, max_days: int = 31) -> list[tuple[str, str]]:
    """Split a date range into non-overlapping chunks of at most max_days (inclusive)."""
    chunks: list[tuple[str, str]] = []
    cur = start_dt
    while cur <= end_dt:
        chunk_end = min(cur + timedelta(days=max_days - 1), end_dt)
        chunks.append((cur.strftime("%Y-%m-%d"), chunk_end.strftime("%Y-%m-%d")))
        cur = chunk_end + timedelta(days=1)
    return chunks


def fetch_contract_status_report_rows(
    start_date: str,
    end_date: str,
    org_id: object,
    token_authorization: str,
) -> tuple[list[dict], str | None]:
    """Fetch and aggregate raw status report rows (splitting ranges > 31 days).

    Returns:
        (aggregated_rows, error_message). `error_message` is None on success.
    """
    try:
        start_dt = _parse_input_date(start_date)
        end_dt = _parse_input_date(end_date)
    except ValueError:
        return [], "Lỗi: Định dạng ngày tháng không hợp lệ. Vui lòng sử dụng định dạng dd/mm/yyyy hoặc yyyy-MM-dd."

    if start_dt > end_dt:
        return [], "Lỗi: Ngày bắt đầu không được lớn hơn ngày kết thúc."

    if not token_authorization:
        return [], "Lỗi: Không tìm thấy token xác thực."

    api_endpoint = os.getenv("URL_CONTRACT_STATUS_REPORT")
    if not api_endpoint:
        return [], "Lỗi: Không tìm thấy URL API báo cáo trạng thái hợp đồng trong biến môi trường."

    if "econtractdev.mobifone.ai/api/" in api_endpoint:
        api_endpoint = api_endpoint.replace(
            "econtractdev.mobifone.ai/api/",
            "econtractdev.mobifone.ai/service/api/",
        )

    url = f"{api_endpoint.rstrip('/')}/{org_id}"
    headers = {
        "Authorization": f"Bearer {token_authorization}",
        "Content-Type": "application/json",
    }

    chunks = _split_date_range(start_dt, end_dt, max_days=31)
    aggregated_rows: list[dict] = []

    try:
        for chunk_from, chunk_to in chunks:
            params = {
                "from_date": chunk_from,
                "to_date": chunk_to,
                "status": -1,
                "fetch_child_data": "true",
            }
            logger.info("Params: %s", params)
            logger.info("URL: %s", url)

            response = requests.get(url, headers=headers, params=params, timeout=30)
            if response.status_code != 200:
                return [], f"Lỗi: API báo cáo trạng thái hợp đồng trả về mã trạng thái {response.status_code}."

            chunk_data = response.json()
            if not isinstance(chunk_data, list):
                chunk_data = [chunk_data] if isinstance(chunk_data, dict) else []

            if not aggregated_rows:
                for row in chunk_data:
                    if isinstance(row, dict):
                        aggregated_rows.append(dict(row))
            else:
                for idx, row in enumerate(chunk_data):
                    if not isinstance(row, dict):
                        continue
                    row_name = row.get("orgName")
                    target = None
                    if idx < len(aggregated_rows) and aggregated_rows[idx].get("orgName") == row_name:
                        target = aggregated_rows[idx]
                    else:
                        for existing in aggregated_rows:
                            if existing.get("orgName") == row_name:
                                target = existing
                                break
                    if target is not None:
                        for k in COUNTER_KEYS:
                            if k in row and isinstance(row[k], (int, float)):
                                target[k] = int(target.get(k) or 0) + int(row[k])
                    else:
                        aggregated_rows.append(dict(row))

        logger.info("Aggregated Response (%d chunks): %s", len(chunks), aggregated_rows)
        return aggregated_rows, None
    except requests.RequestException as e:
        logger.error("Report request failed: %s", e)
        return [], "Lỗi: Đã xảy ra sự cố kết nối khi gọi API báo cáo trạng thái hợp đồng."


@tool("contract_status_report")
async def contract_status_report(
    start_date: str, end_date: str, runtime: ToolRuntime[ContextT, ThreadState]
) -> str:
    """Tạo báo cáo thống kê số lượng hợp đồng theo trạng thái (Statistical Quantity Report).

    CHỈ SỬ DỤNG TOOL NÀY khi người dùng yêu cầu rõ ràng về "báo cáo thống kê số lượng", "báo cáo tổng hợp số lượng hợp đồng", hoặc hỏi tổng số lượng hợp đồng theo trạng thái của tổ chức.
    TUYỆT ĐỐI KHÔNG dùng tool này khi người dùng yêu cầu "liệt kê các hợp đồng", "xem trạng thái hợp đồng", hoặc "tra cứu trạng thái các hợp đồng tạo trong tháng..." (trong các trường hợp đó, BẮT BUỘC phải dùng `search_created_contract_information` để hiển thị danh sách tài liệu kèm trạng thái).

    Args:
        start_date: Ngày bắt đầu báo cáo theo định dạng dd/mm/yyyy hoặc yyyy-MM-dd (ví dụ: 01/10/2026).
        end_date: Ngày kết thúc báo cáo theo định dạng dd/mm/yyyy hoặc yyyy-MM-dd (ví dụ: 31/10/2026). Nếu khoảng thời gian > 31 ngày (như cả Quý hoặc cả Năm), tool sẽ tự động chia thành các khoảng <= 31 ngày không chồng lấn và cộng tổng.
    """
    org_id = runtime.config.get("configurable", {}).get("org_id", None)
    token_authorization = runtime.config.get("configurable", {}).get(
        "token_authorization", None
    )

    aggregated_rows, err = fetch_contract_status_report_rows(
        start_date=start_date,
        end_date=end_date,
        org_id=org_id,
        token_authorization=token_authorization or "",
    )
    if err:
        return err

    output_payload = {
        "note_for_agent": (
            "QUY TẮC DIỄN GIẢI BẮT BUỘC (Theo đặc tả tích hợp Mục 4.2.1 & 5.2): "
            "1. Phần tử đầu tiên (data[0]) là TỔNG TOÀN CÂY TỔ CHỨC (đã bao gồm số liệu của tất cả các đơn vị con bên dưới). "
            "Các phần tử tiếp theo (data[1..n]) là từng đơn vị con trực tiếp. TUYỆT ĐỐI KHÔNG cộng dồn dòng đầu tiên với các dòng đơn vị con. "
            "2. Ý nghĩa các trường: processed = Đã hoàn thành, processing = Đang xử lý, prepare_expires = Sắp hết hạn (tập con của Đang xử lý, không cộng riêng vào total), "
            "rejected = Từ chối, canceled = Đã hủy, expired = Quá hạn, liquidated = Đã thanh lý, total = Tổng số hợp đồng. "
            "3. Khi trả lời người dùng, hãy dùng tên tiếng Việt thuần túy (ví dụ: 'Đã hoàn thành', 'Đang xử lý'), không in tên biến tiếng Anh như '(trạng thái processed)'."
        ),
        "data": aggregated_rows,
    }
    return json.dumps(output_payload, ensure_ascii=False)