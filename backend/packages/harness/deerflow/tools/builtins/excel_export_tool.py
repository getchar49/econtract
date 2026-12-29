from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Literal, Optional

from langchain.tools import ToolRuntime, tool
from langgraph.typing import ContextT

from deerflow.agents.thread_state import ThreadState
from deerflow.tools.builtins.excel_export_service import (
    DEFAULT_TTL_SECONDS,
    ReportFileError,
    build_contract_list_excel,
    extract_contract_id,
    fetch_ai_agent_contracts,
    save_report_file,
    verify_econtract_token,
)
from deerflow.tools.builtins.search_contract_information_tool import STATUS_MAPPING

logger = logging.getLogger(__name__)

MAX_STATUS_REPORT_DAYS = 31

REPORT_TYPE_TO_SOURCE = {
    "created_contracts": ("CREATED", "DANH SÁCH HỢP ĐỒNG ĐÃ TẠO"),
    "received_contracts": ("RECEIVED", "DANH SÁCH HỢP ĐỒNG ĐÃ NHẬN"),
    "shared_contracts": ("SHARED", "DANH SÁCH HỢP ĐỒNG ĐƯỢC CHIA SẺ"),
    "all_contracts": ("ALL", "DANH SÁCH TỔNG HỢP HỢP ĐỒNG"),
}


def _parse_date_iso(value: str) -> Optional[datetime]:
    s = (value or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _parse_positive_int(value: object) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        num = int(str(value).strip())
    except (ValueError, TypeError):
        return None
    return num if num > 0 else None


def _record_excel_action(configurable: Optional[dict[str, Any]], payload: dict[str, Any]) -> None:
    if not isinstance(configurable, dict):
        return
    sse_action = configurable.get("_sse_action")
    if isinstance(sse_action, dict):
        sse_action["excel"] = payload


def _export_statistical_report_excel(
    *,
    report_type: str,
    token_authorization: str,
    org_id: object = None,
    target_org_id: object = None,
    start_date: str = "",
    end_date: str = "",
    fetch_child_data: bool = False,
    text_search: str = "",
    status: int = -1,
    contract_status: int = -1,
    keyword: str = "",
    contract_no: str = "",
    handler_name: str = "",
    name_or_email_customer: str = "",
    configurable: Optional[dict[str, Any]] = None,
) -> str:
    if not token_authorization:
        return "Lỗi: Không tìm thấy token xác thực."

    normalized_type = (report_type or "").strip().lower()
    if normalized_type == "rp-by-status":
        normalized_type = "status_summary"

    if normalized_type == "status_summary":
        start_dt = _parse_date_iso(start_date)
        end_dt = _parse_date_iso(end_date)
        if start_dt is None or end_dt is None:
            return "Lỗi: Báo cáo trạng thái bắt buộc có ngày bắt đầu và ngày kết thúc hợp lệ (YYYY-MM-DD hoặc dd/mm/yyyy)."
        if start_dt > end_dt:
            return "Lỗi: Ngày bắt đầu không được sau ngày kết thúc."
        if (end_dt - start_dt).days + 1 > MAX_STATUS_REPORT_DAYS:
            return (
                "Báo cáo trạng thái hỗ trợ tối đa 31 ngày. "
                "Bạn vui lòng chọn lại khoảng thời gian để xuất Excel."
            )

        effective_org_id = _parse_positive_int(target_org_id) or _parse_positive_int(org_id)
        if effective_org_id is None:
            return "Lỗi: Không xác định được mã tổ chức hợp lệ để xuất báo cáo trạng thái."

        excel_payload = {
            "code": "rp-by-status",
            "orgId": effective_org_id,
            "filters": {
                "from_date": start_dt.strftime("%Y-%m-%d"),
                "to_date": end_dt.strftime("%Y-%m-%d"),
                "fetchChildData": bool(fetch_child_data),
                "textSearch": (text_search or "").strip(),
            },
        }
        _record_excel_action(configurable, excel_payload)
        return (
            "Bạn có thể tải báo cáo trạng thái hợp đồng.\n"
            "⚠️ CHỈ DẪN: Thông báo ngắn gọn rằng báo cáo trạng thái đã sẵn sàng để tải; "
            "không tự ghép hay chèn URL tải file vào nội dung trả lời."
        )

    if normalized_type not in REPORT_TYPE_TO_SOURCE:
        return (
            "Lỗi: `report_type` không hợp lệ. Chỉ chấp nhận: "
            "'status_summary', 'created_contracts', 'received_contracts', 'shared_contracts', 'all_contracts'."
        )

    source, title = REPORT_TYPE_TO_SOURCE[normalized_type]
    from_iso = None
    to_iso = None
    if start_date:
        parsed_start = _parse_date_iso(start_date)
        if parsed_start is None:
            return "Lỗi: Định dạng `start_date` không hợp lệ."
        from_iso = parsed_start.strftime("%Y-%m-%d")
    if end_date:
        parsed_end = _parse_date_iso(end_date)
        if parsed_end is None:
            return "Lỗi: Định dạng `end_date` không hợp lệ."
        to_iso = parsed_end.strftime("%Y-%m-%d")
    if from_iso and to_iso and from_iso > to_iso:
        return "Lỗi: Ngày bắt đầu không được sau ngày kết thúc."

    effective_org_id = _parse_positive_int(target_org_id) or _parse_positive_int(org_id)

    try:
        caller = verify_econtract_token(token_authorization)
    except ReportFileError as exc:
        return f"Lỗi xác thực phiên làm việc: {exc.detail}"

    source_query: dict[str, Any] = {
        "source": source,
        "organization_id": effective_org_id if source in ("RECEIVED", "SHARED", "ALL") else None,
        "keyword": (keyword or "").strip() or None,
        "from_date": from_iso,
        "to_date": to_iso,
        "status": status if status is not None and status != -1 else None,
        "contract_status": contract_status if contract_status is not None and contract_status != -1 else None,
        "contract_no": (contract_no or "").strip() or None,
        "handler_name": (handler_name or "").strip() or None,
        "name_or_email_customer": (name_or_email_customer or "").strip() or None,
    }
    source_query = {k: v for k, v in source_query.items() if v is not None}

    try:
        contracts, total_records = fetch_ai_agent_contracts(
            token_authorization=token_authorization,
            **source_query,
        )
    except ReportFileError as exc:
        return exc.detail

    if not contracts:
        return "Không có hợp đồng nào thỏa mãn điều kiện lọc để xuất Excel."

    subtitle_parts = [f"Tổng số: {total_records} hợp đồng"]
    if from_iso or to_iso:
        subtitle_parts.append(f"Thời gian: {from_iso or '...'} - {to_iso or '...'}")
    filename, xlsx_bytes = build_contract_list_excel(
        contracts,
        title=title,
        subtitle=" | ".join(subtitle_parts),
        status_mapping=STATUS_MAPPING,
    )

    contract_ids = [cid for item in contracts if (cid := extract_contract_id(item))]

    try:
        stored = save_report_file(
            filename=filename,
            content=xlsx_bytes,
            owner_user_id=caller.user_id,
            owner_org_id=caller.org_id,
            source_query=source_query,
            contract_ids=contract_ids,
            ttl_seconds=DEFAULT_TTL_SECONDS,
        )
    except ReportFileError as exc:
        return exc.detail
    except Exception as exc:
        logger.exception("Failed to save Excel report file")
        return f"Lỗi khi tạo file Excel: {exc}"

    _record_excel_action(configurable, {"fileId": stored.file_id})
    return (
        "Đã tạo file Excel. File có hiệu lực 30 phút kể từ lúc tạo.\n"
        "⚠️ CHỈ DẪN: Thông báo cho người dùng rằng file Excel đã sẵn sàng và có hiệu lực 30 phút; "
        "không đưa fileId, đường dẫn nội bộ hay tự tạo URL tải file vào câu trả lời."
    )


@tool("export_statistical_report_excel")
def export_statistical_report_excel(
    runtime: ToolRuntime[ContextT, ThreadState],
    report_type: Literal[
        "status_summary",
        "created_contracts",
        "received_contracts",
        "shared_contracts",
        "all_contracts",
    ],
    start_date: Optional[str] = "",
    end_date: Optional[str] = "",
    target_org_id: Optional[int] = None,
    fetch_child_data: Optional[bool] = False,
    text_search: Optional[str] = "",
    status: Optional[int] = -1,
    contract_status: Optional[int] = -1,
    keyword: Optional[str] = "",
    contract_no: Optional[str] = "",
    handler_name: Optional[str] = "",
    name_or_email_customer: Optional[str] = "",
) -> str:
    """Xuất Excel cho báo cáo thống kê hoặc danh sách hợp đồng khi người dùng yêu cầu rõ ràng.

    QUY TẮC:
    1. Chỉ gọi khi người dùng yêu cầu xuất Excel; không gọi khi người dùng chỉ hỏi xem số liệu.
    2. Nếu người dùng yêu cầu "xuất Excel kết quả vừa rồi", giữ đúng report_type, tổ chức và bộ lọc từ lượt trước.
    3. Với `status_summary` (rp-by-status), tối đa 31 ngày tính cả hai đầu; vượt quá thì nhắc chọn lại.
    """
    configurable = runtime.config.get("configurable", {})
    return _export_statistical_report_excel(
        report_type=report_type,
        token_authorization=configurable.get("token_authorization") or "",
        org_id=configurable.get("org_id"),
        target_org_id=target_org_id,
        start_date=start_date or "",
        end_date=end_date or "",
        fetch_child_data=bool(fetch_child_data),
        text_search=text_search or "",
        status=status if status is not None else -1,
        contract_status=contract_status if contract_status is not None else -1,
        keyword=keyword or "",
        contract_no=contract_no or "",
        handler_name=handler_name or "",
        name_or_email_customer=name_or_email_customer or "",
        configurable=configurable,
    )
