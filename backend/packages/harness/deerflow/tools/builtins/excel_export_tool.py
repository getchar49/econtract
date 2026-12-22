"""Tool for exporting statistical contract reports to Excel (.xlsx) (TN2).

Supports exporting directly from a statistical request OR from the previous
conversation turn's filters (context carryover). Delivery mode is controlled
via `.env` (`URL_ECONTRACT_UPLOAD_EXCEL` or `URL_ECONTRACT_EXCEL_PROXY_PATTERN`).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Literal, Optional

from langchain.tools import ToolRuntime, tool
from langgraph.typing import ContextT

from deerflow.agents.thread_state import ThreadState
from deerflow.tools.builtins.contract_status_report_tool import (
    fetch_contract_status_report_rows,
)
from deerflow.tools.builtins.excel_export_service import (
    build_contract_list_excel,
    build_contract_status_report_excel,
    handoff_excel_file,
)
from deerflow.tools.builtins.search_contract_information_tool import (
    STATUS_MAPPING,
    fetch_all_created_contracts,
    fetch_all_received_contracts,
)

logger = logging.getLogger(__name__)


def _resolve_thread_output_dir(bot_id: str, thread_id: str) -> Path:
    """Resolve DeerFlow thread output dir so `artifacts.py` can serve files if proxy mode is used."""
    custom_dir = (os.getenv("EXCEL_EXPORT_DIR") or "").strip()
    if custom_dir:
        return Path(custom_dir)
    try:
        from deerflow.config.paths import get_paths

        return get_paths(bot_id=bot_id).resolve_virtual_path(thread_id, "/mnt/user-data/outputs")
    except Exception:
        base_home = Path(os.getenv("DEER_FLOW_HOME", "/app/backend/.deer-flow"))
        return base_home / (bot_id or "default") / "threads" / (thread_id or "default") / "user-data" / "outputs"


def _export_statistical_report_excel(
    *,
    report_type: str,
    token_authorization: str,
    org_id: object = None,
    bot_id: str = "default",
    thread_id: str = "default",
    start_date: str = "",
    end_date: str = "",
    status: int = -1,
    contract_status: int = -1,
    keyword: str = "",
    contract_no: str = "",
    handler_name: str = "",
    name_or_email_customer: str = "",
) -> str:
    if not token_authorization:
        return "Lỗi: Không tìm thấy token xác thực."

    normalized_type = (report_type or "").strip().lower()
    if normalized_type not in ("status_summary", "created_contracts", "received_contracts"):
        return (
            "Lỗi: `report_type` không hợp lệ. Chỉ chấp nhận một trong các giá trị: "
            "'status_summary', 'created_contracts', 'received_contracts'."
        )

    total_records = 0
    exported_records = 0

    if normalized_type == "status_summary":
        if not start_date or not end_date:
            return "Lỗi: Báo cáo tổng hợp theo trạng thái (`status_summary`) bắt buộc cần `start_date` và `end_date`."
        rows, err = fetch_contract_status_report_rows(
            start_date=start_date,
            end_date=end_date,
            org_id=org_id,
            token_authorization=token_authorization,
        )
        if err:
            return err
        if not rows:
            return "Không có dữ liệu báo cáo thống kê trong khoảng thời gian đã chọn để xuất Excel."
        filename, xlsx_bytes = build_contract_status_report_excel(rows, start_date, end_date)
        total_records = len(rows)
        exported_records = len(rows)

    elif normalized_type == "created_contracts":
        contracts, total_records, err = fetch_all_created_contracts(
            token_authorization=token_authorization,
            keyword=keyword,
            contract_no=contract_no,
            from_date=start_date,
            to_date=end_date,
            status=status,
            handler_name=handler_name,
        )
        if err:
            return err
        if not contracts:
            return "Không có hợp đồng đã tạo nào thỏa mãn điều kiện lọc để xuất Excel."
        subtitle_parts = [f"Tổng số trên hệ thống: {total_records} hợp đồng (đã xuất: {len(contracts)})"]
        if start_date or end_date:
            subtitle_parts.append(f"Thời gian: {start_date or '...'} - {end_date or '...'}")
        filename, xlsx_bytes = build_contract_list_excel(
            contracts,
            title="DANH SÁCH HỢP ĐỒNG ĐÃ TẠO",
            subtitle=" | ".join(subtitle_parts),
            status_mapping=STATUS_MAPPING,
        )
        exported_records = len(contracts)

    else:  # received_contracts
        if not org_id:
            return "Lỗi: Không tìm thấy thông tin tổ chức (`org_id`) để xuất danh sách hợp đồng đã nhận."
        contracts, total_records, err = fetch_all_received_contracts(
            token_authorization=token_authorization,
            organization_id=org_id,
            keyword=keyword,
            contract_no=contract_no,
            from_date=start_date,
            to_date=end_date,
            contractStatus=contract_status,
            status=status,
            name_or_email_customer=name_or_email_customer,
        )
        if err:
            return err
        if not contracts:
            return "Không có hợp đồng đã nhận nào thỏa mãn điều kiện lọc để xuất Excel."
        subtitle_parts = [f"Tổng số trên hệ thống: {total_records} hợp đồng (đã xuất: {len(contracts)})"]
        if start_date or end_date:
            subtitle_parts.append(f"Thời gian: {start_date or '...'} - {end_date or '...'}")
        filename, xlsx_bytes = build_contract_list_excel(
            contracts,
            title="DANH SÁCH HỢP ĐỒNG ĐÃ NHẬN",
            subtitle=" | ".join(subtitle_parts),
            status_mapping=STATUS_MAPPING,
        )
        exported_records = len(contracts)

    try:
        output_dir = _resolve_thread_output_dir(bot_id=bot_id, thread_id=thread_id)
        handoff = handoff_excel_file(
            filename=filename,
            content=xlsx_bytes,
            token_authorization=token_authorization,
            output_dir=output_dir,
            bot_id=bot_id,
            thread_id=thread_id,
        )
    except Exception as exc:
        logger.exception("Failed to generate/handoff Excel file")
        return f"Lỗi khi xuất file Excel: {exc}"

    final_name = handoff["filename"]
    download_url = handoff.get("download_url", "")
    truncation_note = (
        f"\n- Lưu ý: Hệ thống có {total_records} bản ghi, file đã xuất tối đa {exported_records} bản ghi mới nhất."
        if total_records > exported_records
        else ""
    )

    if download_url:
        return (
            f"✅ Đã xuất file Excel thành công!\n"
            f"- Tên file: `{final_name}`\n"
            f"- Số dòng dữ liệu: {exported_records}{truncation_note}\n"
            f"- Liên kết tải xuống: [{final_name}]({download_url})\n\n"
            "⚠️ CHỈ DẪN BẮT BUỘC: Hãy hiển thị nguyên văn liên kết Markdown tải file "
            f"`[{final_name}]({download_url})` trong câu trả lời cho người dùng (tuyệt đối không tự sửa đường dẫn)."
        )

    return (
        f"✅ Đã tạo file Excel thành công ở chế độ nội bộ (chưa cấu hình URL tải xuống từ eContract):\n"
        f"- Tên file: `{final_name}`\n"
        f"- Số dòng dữ liệu: {exported_records}{truncation_note}\n"
        f"- Đường dẫn tạm trên server AI: `{handoff.get('local_path', '')}`\n\n"
        "⚠️ CHỈ DẪN: Thông báo cho người dùng rằng file Excel đã được tạo với tên `{final_name}` "
        "nhưng đường dẫn tải xuống qua eContract chưa được cấu hình (tuyệt đối không tự bịa URL)."
    )


@tool("export_statistical_report_excel")
def export_statistical_report_excel(
    runtime: ToolRuntime[ContextT, ThreadState],
    report_type: Literal["status_summary", "created_contracts", "received_contracts"],
    start_date: Optional[str] = "",
    end_date: Optional[str] = "",
    status: Optional[int] = -1,
    contract_status: Optional[int] = -1,
    keyword: Optional[str] = "",
    contract_no: Optional[str] = "",
    handler_name: Optional[str] = "",
    name_or_email_customer: Optional[str] = "",
) -> str:
    """Xuất file Excel (.xlsx) cho câu hỏi dạng thống kê / danh sách hợp đồng khi người dùng yêu cầu.

    QUY TẮC BẮT BUỘC:
    1. CHỈ gọi tool này khi người dùng có yêu cầu xuất Excel (ví dụ: "xuất excel", "tải file excel", "xuất báo cáo ra excel"). KHÔNG tự động gọi nếu người dùng chỉ hỏi xem số liệu.
    2. HỖ TRỢ NGỮ CẢNH TRƯỚC ĐÓ: Nếu ở lượt trước người dùng vừa xem báo cáo thống kê hoặc danh sách hợp đồng theo bộ lọc, và ở lượt này nhắn "xuất excel giúp tôi" / "xuất file báo cáo này", hãy tự lấy lại đúng `report_type` và các bộ lọc (`start_date`, `end_date`, `status`, `keyword`...) từ lượt trước để gọi tool này mà không cần hỏi lại.

    Args:
        report_type:
            - 'status_summary': Báo cáo thống kê số lượng hợp đồng theo trạng thái (từ `contract_status_report`). Bắt buộc có `start_date` và `end_date`.
            - 'created_contracts': Danh sách chi tiết hợp đồng đã tạo theo bộ lọc (tự động phân trang).
            - 'received_contracts': Danh sách chi tiết hợp đồng đã nhận theo bộ lọc (tự động phân trang).
        start_date: Ngày bắt đầu (dd/mm/yyyy hoặc yyyy-MM-dd).
        end_date: Ngày kết thúc (dd/mm/yyyy hoặc yyyy-MM-dd).
        status: Trạng thái hợp đồng (-1: tất cả, 0: Nháp, 20: Đang xử lý, 30: Đã ký hoàn thành, 31: Từ chối, 32: Đã hủy, 40: Đã thanh lý, 2: Hết hạn).
        contract_status: Trạng thái tổng thể hợp đồng (dùng cho `received_contracts`, mặc định -1).
        keyword: Từ khóa tìm kiếm tên/UID tài liệu.
        contract_no: Số hợp đồng.
        handler_name: Tên người xử lý (dùng cho `created_contracts`).
        name_or_email_customer: Tên/email khách hàng hoặc đối tác (dùng cho `received_contracts`).
    """
    config = runtime.config.get("configurable", {})
    return _export_statistical_report_excel(
        report_type=report_type,
        token_authorization=config.get("token_authorization") or "",
        org_id=config.get("org_id"),
        bot_id=str(config.get("bot_id") or "default"),
        thread_id=str(config.get("thread_id") or "default"),
        start_date=start_date or "",
        end_date=end_date or "",
        status=status if status is not None else -1,
        contract_status=contract_status if contract_status is not None else -1,
        keyword=keyword or "",
        contract_no=contract_no or "",
        handler_name=handler_name or "",
        name_or_email_customer=name_or_email_customer or "",
    )
