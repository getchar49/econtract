from __future__ import annotations

import io
import json
import logging
import os
import re
import tempfile
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence

import requests

from deerflow.tools.builtins.econtract_urls import resolve_econtract_api_url

logger = logging.getLogger(__name__)

XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DEFAULT_TTL_SECONDS = 1800
MAX_TTL_MS = DEFAULT_TTL_SECONDS * 1000
MAX_XLSX_BYTES = 10 * 1024 * 1024
DEFAULT_MAX_RECORDS = 2000
PAGE_SIZE = 100
FILE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
VALID_SEARCH_SOURCES = ("CREATED", "RECEIVED", "SHARED", "ALL")


class ReportFileError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True)
class VerifiedCaller:
    user_id: int
    org_id: int


@dataclass(frozen=True)
class StoredReportFile:
    file_id: str
    expires_at_ms: int
    filename: str
    size_bytes: int


@dataclass(frozen=True)
class ExcelColumn:
    key: str
    header: str
    width: Optional[int] = None
    number_format: Optional[str] = None
    align: str = "left"


@dataclass(frozen=True)
class ReportSpec:
    key: str
    sheet_name: str
    title: str
    filename_prefix: str
    columns: Sequence[ExcelColumn]
    highlight_first_row: bool = False
    row_normalizer: Optional[Callable[[int, dict[str, Any]], dict[str, Any]]] = None


CONTRACT_LIST_COLUMNS = (
    ExcelColumn("stt", "STT", width=8, align="center"),
    ExcelColumn("name", "Tên tài liệu", width=38, align="left"),
    ExcelColumn("contract_no", "Số hợp đồng", width=22, align="left"),
    ExcelColumn("status_label", "Trạng thái", width=20, align="left"),
    ExcelColumn("created_at", "Ngày tạo", width=20, align="center"),
    ExcelColumn("sign_time", "Hạn ký", width=20, align="center"),
    ExcelColumn("name_user_create", "Người tạo", width=24, align="left"),
    ExcelColumn("contract_uid", "UID hợp đồng", width=24, align="left"),
)


def _require_openpyxl():
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        raise RuntimeError("Thiếu thư viện openpyxl để xuất file Excel (.xlsx).") from exc
    return openpyxl, Alignment, Border, Font, PatternFill, Side, get_column_letter


def _parse_positive_int(value: object) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        num = int(str(value).strip())
    except (ValueError, TypeError):
        return None
    return num if num > 0 else None


def strip_bearer_prefix(raw: str) -> str:
    s = (raw or "").strip()
    if s.lower().startswith("bearer "):
        return s[7:].strip()
    return s


def sanitize_filename(name: str, default_stem: str = "bao_cao_thong_ke") -> str:
    stem = Path(name or default_stem).stem
    stem = re.sub(r"[^\w\-.]+", "_", stem, flags=re.UNICODE).strip("._") or default_stem
    return f"{stem}.xlsx"


def get_report_storage_dir() -> Path:
    custom = (os.getenv("EXCEL_EXPORT_DIR") or "").strip()
    if custom:
        return Path(custom)
    return Path(tempfile.gettempdir()) / "econtract_report_files"


def extract_contract_id(item: Mapping[str, Any]) -> str:
    for key in ("contract_id", "id", "contract_uid"):
        val = item.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def verify_econtract_token(raw_token: str, timeout: float = 5.0) -> VerifiedCaller:
    token = strip_bearer_prefix(raw_token)
    if not token:
        raise ReportFileError(401, "Token không hợp lệ hoặc thiếu xác thực.")

    url = resolve_econtract_api_url("URL_VERIFY_TOKEN", "/api/v1/token")
    if not url:
        raise ReportFileError(503, "Chưa cấu hình URL xác thực token eContract.")

    try:
        resp = requests.post(
            url,
            json={"access_token": token},
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        logger.warning("Token verification request failed: %s", exc.__class__.__name__)
        raise ReportFileError(503, "Không thể xác thực phiên làm việc lúc này.") from exc

    if resp.status_code in (401, 403):
        raise ReportFileError(401, "Token không hợp lệ hoặc phiên đã hết hạn.")
    if resp.status_code != 200:
        raise ReportFileError(503, "Dịch vụ xác thực phiên tạm thời không khả dụng.")

    try:
        body = resp.json()
    except ValueError as exc:
        raise ReportFileError(503, "Phản hồi xác thực phiên không hợp lệ.") from exc

    if not isinstance(body, dict) or body.get("success") is not True or body.get("type") != 0:
        raise ReportFileError(401, "Token không hợp lệ hoặc phiên đã hết hạn.")

    customer = body.get("customer")
    if not isinstance(customer, dict):
        raise ReportFileError(401, "Không xác định được thông tin người dùng từ phiên.")

    user_id = _parse_positive_int(customer.get("id"))
    org_id = _parse_positive_int(customer.get("organization_id"))
    if user_id is None or org_id is None:
        raise ReportFileError(401, "Thiếu thông tin người dùng hoặc tổ chức từ phiên.")

    return VerifiedCaller(user_id=user_id, org_id=org_id)


def fetch_ai_agent_contracts(
    *,
    token_authorization: str,
    source: str,
    organization_id: Optional[int] = None,
    keyword: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    status: Optional[int] = None,
    contract_status: Optional[int] = None,
    contract_no: Optional[str] = None,
    handler_name: Optional[str] = None,
    name_or_email_customer: Optional[str] = None,
    max_records: Optional[int] = None,
    deadline: Optional[float] = None,
) -> tuple[list[dict[str, Any]], int]:
    token = strip_bearer_prefix(token_authorization)
    if not token:
        raise ReportFileError(401, "Token không hợp lệ hoặc phiên đã hết hạn.")

    norm_source = (source or "").strip().upper()
    if norm_source not in VALID_SEARCH_SOURCES:
        raise ReportFileError(400, f"Nguồn tra cứu không hợp lệ: {source}")

    url = resolve_econtract_api_url(
        "URL_AI_AGENT_CONTRACT_SEARCH",
        "/api/v1/contracts/ai-agent/contracts/search",
    )
    if not url:
        raise ReportFileError(503, "Chưa cấu hình URL API tra cứu hợp đồng.")

    cap = max_records if max_records is not None else int(
        os.getenv("EXCEL_EXPORT_MAX_RECORDS", str(DEFAULT_MAX_RECORDS))
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    base_payload: dict[str, Any] = {
        "source": norm_source,
        "order_desc": True,
        "size": PAGE_SIZE,
    }
    if organization_id is not None:
        base_payload["organization_id"] = int(organization_id)
    if keyword:
        base_payload["keyword"] = keyword
    if from_date:
        base_payload["from_date"] = from_date
    if to_date:
        base_payload["to_date"] = to_date
    if status is not None and status != -1:
        base_payload["status"] = int(status)
    if contract_status is not None and contract_status != -1:
        base_payload["contract_status"] = int(contract_status)
    if contract_no:
        base_payload["contract_no"] = contract_no
    if handler_name:
        base_payload["handler_name"] = handler_name
    if name_or_email_customer:
        base_payload["name_or_email_customer"] = name_or_email_customer

    collected: list[dict[str, Any]] = []
    total_elements = 0
    page = 0

    while True:
        timeout = 15.0
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0.5:
                raise ReportFileError(503, "Hết thời gian kiểm tra quyền truy cập dữ liệu nguồn.")
            timeout = min(timeout, remaining)

        payload = dict(base_payload, page=page)
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
        except requests.RequestException as exc:
            logger.warning("Contract search request failed: %s", exc.__class__.__name__)
            raise ReportFileError(503, "Không thể kết nối API tra cứu hợp đồng.") from exc

        if resp.status_code == 401:
            raise ReportFileError(401, "Token không hợp lệ hoặc phiên đã hết hạn.")
        if resp.status_code == 403:
            raise ReportFileError(403, "Tài khoản không có quyền truy cập dữ liệu hợp đồng này.")
        if resp.status_code == 400:
            raise ReportFileError(
                400,
                "Kết quả vượt giới hạn truy vấn (ví dụ chế độ ALL có nguồn vượt 100 bản ghi). "
                "Vui lòng thu hẹp bộ lọc hoặc chọn nguồn cụ thể (CREATED, RECEIVED, SHARED).",
            )
        if resp.status_code != 200:
            raise ReportFileError(503, f"API tra cứu hợp đồng trả về mã {resp.status_code}.")

        try:
            data = resp.json()
        except ValueError as exc:
            raise ReportFileError(503, "Dữ liệu trả về từ API tra cứu hợp đồng không hợp lệ.") from exc

        entities = data.get("entities") if isinstance(data, dict) else []
        if not isinstance(entities, list):
            entities = []

        if page == 0:
            total_elements = int(data.get("total_elements") or len(entities))
            if total_elements > cap:
                raise ReportFileError(
                    400,
                    f"Kết quả có {total_elements} bản ghi, vượt giới hạn xuất tối đa {cap} bản ghi. "
                    "Vui lòng thu hẹp bộ lọc thời gian hoặc từ khóa để xuất đầy đủ dữ liệu.",
                )

        if not entities:
            break

        collected.extend(item for item in entities if isinstance(item, dict))
        total_pages = int(data.get("total_pages") or 1)
        page += 1
        if page >= total_pages or len(collected) >= total_elements:
            break

    return collected, total_elements


def build_excel_workbook_bytes(
    *,
    sheet_name: str,
    title: str,
    columns: Sequence[ExcelColumn],
    rows: Sequence[dict[str, Any]],
    subtitle: str = "",
    highlight_first_row: bool = False,
) -> bytes:
    openpyxl, Alignment, Border, Font, PatternFill, Side, get_column_letter = _require_openpyxl()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = (sheet_name or "BaoCao")[:31]

    thin_side = Side(style="thin", color="D0D7DE")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    title_font = Font(name="Calibri", size=14, bold=True, color="0F2942")
    subtitle_font = Font(name="Calibri", size=10, italic=True, color="4B5563")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="0B5ED7", end_color="0B5ED7", fill_type="solid")
    total_font = Font(name="Calibri", size=11, bold=True, color="0F2942")
    total_fill = PatternFill(start_color="E8F1FD", end_color="E8F1FD", fill_type="solid")
    body_font = Font(name="Calibri", size=11, color="111827")

    num_cols = max(1, len(columns))
    current_row = 1

    if title:
        ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row, end_column=num_cols)
        cell = ws.cell(row=current_row, column=1, value=title)
        cell.font = title_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[current_row].height = 26
        current_row += 1

    if subtitle:
        ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row, end_column=num_cols)
        cell = ws.cell(row=current_row, column=1, value=subtitle)
        cell.font = subtitle_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[current_row].height = 18
        current_row += 1

    if title or subtitle:
        current_row += 1

    header_row_idx = current_row
    max_widths: list[int] = [len(col.header) for col in columns]

    for col_idx, col in enumerate(columns, start=1):
        cell = ws.cell(row=header_row_idx, column=col_idx, value=col.header)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = cell_border
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[header_row_idx].height = 24
    ws.freeze_panes = f"A{header_row_idx + 1}"

    data_start_row = header_row_idx + 1
    for r_offset, row_data in enumerate(rows):
        excel_row = data_start_row + r_offset
        is_highlighted = highlight_first_row and r_offset == 0
        for col_idx, col in enumerate(columns, start=1):
            val = row_data.get(col.key, "")
            cell = ws.cell(row=excel_row, column=col_idx, value=val)
            cell.font = total_font if is_highlighted else body_font
            if is_highlighted:
                cell.fill = total_fill
            cell.border = cell_border
            cell.alignment = Alignment(horizontal=col.align, vertical="center", wrap_text=True)
            if col.number_format and isinstance(val, (int, float)):
                cell.number_format = col.number_format

            text_len = len(str(val)) if val is not None else 0
            if text_len > max_widths[col_idx - 1]:
                max_widths[col_idx - 1] = text_len

    for col_idx, col in enumerate(columns, start=1):
        width = col.width if col.width is not None else min(max(max_widths[col_idx - 1] + 4, 12), 45)
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def build_report_from_spec(
    spec: ReportSpec,
    rows: Sequence[dict[str, Any]],
    subtitle: str = "",
) -> tuple[str, bytes]:
    normalized_rows = (
        [spec.row_normalizer(idx, row) for idx, row in enumerate(rows)]
        if spec.row_normalizer
        else list(rows)
    )
    content = build_excel_workbook_bytes(
        sheet_name=spec.sheet_name,
        title=spec.title,
        subtitle=subtitle,
        columns=spec.columns,
        rows=normalized_rows,
        highlight_first_row=spec.highlight_first_row and bool(normalized_rows),
    )
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return sanitize_filename(f"{spec.filename_prefix}_{ts}"), content


def build_contract_list_excel(
    contracts: Sequence[dict[str, Any]],
    title: str = "DANH SÁCH HỢP ĐỒNG",
    subtitle: str = "",
    status_mapping: Optional[Mapping[int, str]] = None,
) -> tuple[str, bytes]:
    mapping = status_mapping or {}

    def _normalize(idx: int, item: dict[str, Any]) -> dict[str, Any]:
        raw_status = item.get("status") if item.get("status") is not None else item.get("contract_status")
        try:
            status_label = mapping.get(int(raw_status), str(raw_status))
        except (ValueError, TypeError):
            status_label = str(raw_status or "")
        return {
            "stt": idx + 1,
            "name": item.get("name") or item.get("document_name") or item.get("contract_name") or "",
            "contract_no": item.get("contract_no") or item.get("document_no") or "",
            "status_label": status_label,
            "created_at": item.get("created_at") or "",
            "sign_time": item.get("sign_time") or "",
            "name_user_create": item.get("name_user_create") or item.get("created_by") or "",
            "contract_uid": item.get("contract_uid") or item.get("contract_id") or "",
        }

    spec = ReportSpec(
        key="contract_list",
        sheet_name="DanhSachHopDong",
        title=title,
        filename_prefix="danh_sach_hop_dong",
        columns=CONTRACT_LIST_COLUMNS,
        row_normalizer=_normalize,
    )
    effective_subtitle = subtitle or f"Tổng số: {len(contracts)} hợp đồng | Xuất lúc: {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    return build_report_from_spec(spec, contracts, subtitle=effective_subtitle)


def _unlink_silent(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def cleanup_expired_report_files(directory: Path, now_ms: Optional[int] = None) -> int:
    if not directory.exists() or not directory.is_dir():
        return 0
    current_ms = int(time.time() * 1000) if now_ms is None else now_ms
    deleted = 0
    for meta_path in directory.glob("*.meta.json"):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            expires_at_ms = int(meta.get("expires_at_ms") or 0)
            if current_ms >= expires_at_ms:
                file_id = meta_path.name[: -len(".meta.json")]
                _unlink_silent(directory / f"{file_id}.xlsx")
                _unlink_silent(meta_path)
                deleted += 1
        except (OSError, ValueError, TypeError):
            continue
    return deleted


def save_report_file(
    *,
    filename: str,
    content: bytes,
    owner_user_id: int,
    owner_org_id: int,
    source_query: dict[str, Any],
    contract_ids: Sequence[str],
    output_dir: Optional[Path] = None,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    now_ms: Optional[int] = None,
) -> StoredReportFile:
    if len(content) > MAX_XLSX_BYTES:
        raise ReportFileError(400, "File Excel vượt giới hạn tối đa 10 MiB. Vui lòng thu hẹp bộ lọc.")

    base_dir = (output_dir or get_report_storage_dir()).resolve()
    base_dir.mkdir(parents=True, exist_ok=True)

    created_at_ms = int(time.time() * 1000) if now_ms is None else now_ms
    cleanup_expired_report_files(base_dir, now_ms=created_at_ms)

    effective_ttl_ms = min(max(int(ttl_seconds), 1) * 1000, MAX_TTL_MS)
    expires_at_ms = created_at_ms + effective_ttl_ms
    file_id = f"rpt_{uuid.uuid4().hex[:16]}"

    xlsx_path = (base_dir / f"{file_id}.xlsx").resolve()
    meta_path = (base_dir / f"{file_id}.meta.json").resolve()
    xlsx_path.relative_to(base_dir)
    meta_path.relative_to(base_dir)

    meta = {
        "file_id": file_id,
        "filename": sanitize_filename(filename),
        "owner_user_id": int(owner_user_id),
        "owner_org_id": int(owner_org_id),
        "created_at_ms": created_at_ms,
        "expires_at_ms": expires_at_ms,
        "source_query": dict(source_query),
        "contract_ids": sorted({str(cid) for cid in contract_ids if str(cid).strip()}),
    }

    xlsx_path.write_bytes(content)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    return StoredReportFile(
        file_id=file_id,
        expires_at_ms=expires_at_ms,
        filename=meta["filename"],
        size_bytes=len(content),
    )


def serve_report_file(
    *,
    file_id: str,
    authorization_header: str,
    output_dir: Optional[Path] = None,
    now_ms: Optional[int] = None,
) -> tuple[bytes, dict[str, str]]:
    if not FILE_ID_PATTERN.fullmatch(file_id or ""):
        raise ReportFileError(404, "Không tìm thấy tệp báo cáo.")

    raw_token = strip_bearer_prefix(authorization_header)
    if not raw_token:
        raise ReportFileError(401, "Thiếu thông tin xác thực.")

    deadline = time.monotonic() + 18.0
    caller = verify_econtract_token(raw_token, timeout=5.0)

    base_dir = (output_dir or get_report_storage_dir()).resolve()
    xlsx_path = (base_dir / f"{file_id}.xlsx").resolve()
    meta_path = (base_dir / f"{file_id}.meta.json").resolve()
    try:
        xlsx_path.relative_to(base_dir)
        meta_path.relative_to(base_dir)
    except ValueError as exc:
        raise ReportFileError(404, "Không tìm thấy tệp báo cáo.") from exc

    if not meta_path.is_file():
        raise ReportFileError(404, "Không tìm thấy tệp báo cáo.")

    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReportFileError(404, "Không tìm thấy tệp báo cáo.") from exc

    current_ms = int(time.time() * 1000) if now_ms is None else now_ms
    expires_at_ms = int(meta.get("expires_at_ms") or 0)
    if current_ms >= expires_at_ms or (expires_at_ms - current_ms) > MAX_TTL_MS:
        _unlink_silent(xlsx_path)
        _unlink_silent(meta_path)
        raise ReportFileError(410, "Tệp báo cáo đã hết hạn.")

    if not xlsx_path.is_file():
        _unlink_silent(meta_path)
        raise ReportFileError(404, "Không tìm thấy tệp báo cáo.")

    if caller.user_id != int(meta.get("owner_user_id") or 0) or caller.org_id != int(meta.get("owner_org_id") or 0):
        raise ReportFileError(403, "Không có quyền tải tệp báo cáo này.")

    source_query = meta.get("source_query")
    expected_ids = {str(cid) for cid in (meta.get("contract_ids") or []) if str(cid).strip()}
    if not isinstance(source_query, dict) or not source_query.get("source"):
        raise ReportFileError(403, "Không xác minh được phạm vi dữ liệu của tệp.")

    try:
        current_contracts, _ = fetch_ai_agent_contracts(
            token_authorization=raw_token,
            deadline=deadline,
            **source_query,
        )
    except ReportFileError as exc:
        if exc.status_code == 401:
            raise
        raise ReportFileError(403, "Không xác minh được quyền truy cập dữ liệu nguồn.") from exc

    current_ids = {extract_contract_id(item) for item in current_contracts}
    current_ids.discard("")
    if expected_ids and not expected_ids.issubset(current_ids):
        raise ReportFileError(403, "Quyền truy cập một phần dữ liệu trong tệp đã thay đổi hoặc bị thu hồi.")

    post_check_ms = int(time.time() * 1000) if now_ms is None else now_ms
    if post_check_ms >= expires_at_ms:
        _unlink_silent(xlsx_path)
        _unlink_silent(meta_path)
        raise ReportFileError(410, "Tệp báo cáo đã hết hạn.")

    xlsx_bytes = xlsx_path.read_bytes()
    if len(xlsx_bytes) > MAX_XLSX_BYTES:
        raise ReportFileError(403, "Tệp báo cáo vượt quá giới hạn cho phép.")

    headers = {
        "X-Report-User-Id": str(caller.user_id),
        "X-Report-Org-Id": str(caller.org_id),
        "X-Report-Authorized": "true",
        "X-Report-Expires-At": str(expires_at_ms),
        "Cache-Control": "no-store",
    }
    return xlsx_bytes, headers
