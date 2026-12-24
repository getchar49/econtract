"""Reusable Excel (.xlsx) export service and temporary file TTL manager for TN2.

Designed to stay decoupled from PTPM's final transport choice:
  - Builds styled `.xlsx` workbooks in memory using `openpyxl`.
  - Provides ready-to-use mappers for Phase 1/2 statistical APIs
    (`contract_status_report` and contract list searches).
  - Supports temporary local storage with automatic TTL cleanup (for eContract
    BE proxy mode) as well as uploading the generated `.xlsx` bytes directly to
    an eContract BE endpoint using the user's Bearer token.
"""

from __future__ import annotations

import io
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

from deerflow.tools.builtins.econtract_urls import (
    resolve_econtract_api_url,
    resolve_econtract_web_url,
)

logger = logging.getLogger(__name__)

DEFAULT_TTL_SECONDS = 3600  # 1 hour


@dataclass(frozen=True)
class ExcelColumn:
    key: str
    header: str
    width: Optional[int] = None
    number_format: Optional[str] = None
    align: str = "left"


@dataclass(frozen=True)
class ReportSpec:
    """Declarative specification for an Excel report template (easy to extend per PTPM spec)."""

    key: str
    sheet_name: str
    title: str
    filename_prefix: str
    columns: Sequence[ExcelColumn]
    highlight_first_row: bool = False
    row_normalizer: Optional[Callable[[int, dict[str, Any]], dict[str, Any]]] = None


def _require_openpyxl():
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        raise RuntimeError(
            "Thiếu thư viện `openpyxl` để xuất file Excel (.xlsx). "
            "Vui lòng cài `openpyxl` trong môi trường Python của container/venv."
        ) from exc
    return openpyxl, Alignment, Border, Font, PatternFill, Side, get_column_letter


def sanitize_filename(name: str, default_stem: str = "bao_cao_thong_ke") -> str:
    """Return a safe `.xlsx` filename without path separators or unsafe chars."""
    stem = Path(name or default_stem).stem
    stem = re.sub(r"[^\w\-.]+", "_", stem, flags=re.UNICODE).strip("._")
    if not stem:
        stem = default_stem
    return f"{stem}.xlsx"


def build_excel_workbook_bytes(
    *,
    sheet_name: str,
    title: str,
    columns: Sequence[ExcelColumn],
    rows: Sequence[dict[str, Any]],
    subtitle: str = "",
    highlight_first_row: bool = False,
) -> bytes:
    """Build a styled `.xlsx` workbook in memory and return raw bytes."""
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
        current_row += 1  # blank spacer row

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
    """Generate `(filename, xlsx_bytes)` from any declarative `ReportSpec`."""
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


STATUS_SUMMARY_REPORT_SPEC = ReportSpec(
    key="status_summary",
    sheet_name="ThongKeTrangThai",
    title="BÁO CÁO THỐNG KÊ SỐ LƯỢNG HỢP ĐỒNG THEO TRẠNG THÁI",
    filename_prefix="bao_cao_thong_ke_hop_dong",
    highlight_first_row=True,
    columns=(
        ExcelColumn("stt", "STT", width=8, align="center"),
        ExcelColumn("orgName", "Đơn vị / Tổ chức", width=36, align="left"),
        ExcelColumn("processed", "Đã hoàn thành", width=16, number_format="#,##0", align="right"),
        ExcelColumn("processing", "Đang xử lý", width=14, number_format="#,##0", align="right"),
        ExcelColumn("prepare_expires", "Sắp hết hạn", width=14, number_format="#,##0", align="right"),
        ExcelColumn("waiting", "Chờ xử lý", width=14, number_format="#,##0", align="right"),
        ExcelColumn("rejected", "Từ chối", width=12, number_format="#,##0", align="right"),
        ExcelColumn("canceled", "Đã hủy", width=12, number_format="#,##0", align="right"),
        ExcelColumn("expired", "Quá hạn", width=12, number_format="#,##0", align="right"),
        ExcelColumn("liquidated", "Đã thanh lý", width=14, number_format="#,##0", align="right"),
        ExcelColumn("total", "Tổng cộng", width=14, number_format="#,##0", align="right"),
    ),
    row_normalizer=lambda idx, row: {
        "stt": "Tổng" if idx == 0 else idx,
        "orgName": row.get("orgName") or ("Toàn tổ chức" if idx == 0 else f"Đơn vị {idx}"),
        "processed": int(row.get("processed") or 0),
        "processing": int(row.get("processing") or 0),
        "prepare_expires": int(row.get("prepare_expires") or 0),
        "waiting": int(row.get("waiting") or 0),
        "rejected": int(row.get("rejected") or 0),
        "canceled": int(row.get("canceled") or 0),
        "expired": int(row.get("expired") or 0),
        "liquidated": int(row.get("liquidated") or 0),
        "total": int(row.get("total") or 0),
    },
)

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


def build_contract_status_report_excel(
    rows: Sequence[dict[str, Any]],
    start_date: str,
    end_date: str,
) -> tuple[str, bytes]:
    """Build `.xlsx` for `contract_status_report` (data[0] = total tree, data[1..] = child orgs)."""
    subtitle = f"Kỳ báo cáo: từ {start_date} đến {end_date} | Xuất lúc: {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    return build_report_from_spec(STATUS_SUMMARY_REPORT_SPEC, rows, subtitle=subtitle)


def build_contract_list_excel(
    contracts: Sequence[dict[str, Any]],
    title: str = "DANH SÁCH HỢP ĐỒNG THỐNG KÊ",
    subtitle: str = "",
    status_mapping: Optional[Mapping[int, str]] = None,
) -> tuple[str, bytes]:
    """Build `.xlsx` for a list of contracts returned by search APIs."""
    mapping = status_mapping or {}

    def _normalize(idx: int, item: dict[str, Any]) -> dict[str, Any]:
        raw_status = item.get("status")
        try:
            status_label = mapping.get(int(raw_status), str(raw_status))
        except (ValueError, TypeError):
            status_label = str(raw_status or "")
        return {
            "stt": idx + 1,
            "name": item.get("name") or item.get("document_name") or "",
            "contract_no": item.get("contract_no") or item.get("document_no") or "",
            "status_label": status_label,
            "created_at": item.get("created_at") or "",
            "sign_time": item.get("sign_time") or "",
            "name_user_create": item.get("name_user_create") or "",
            "contract_uid": item.get("contract_uid") or "",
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


def cleanup_expired_files(directory: Path, ttl_seconds: int = DEFAULT_TTL_SECONDS, now: Optional[float] = None) -> int:
    """Delete `.xlsx` files older than `ttl_seconds` in `directory`. Returns deleted count."""
    if not directory.exists() or not directory.is_dir():
        return 0
    current_ts = time.time() if now is None else now
    deleted = 0
    for fpath in directory.glob("*.xlsx"):
        try:
            if not fpath.is_file():
                continue
            age = current_ts - fpath.stat().st_mtime
            if age >= ttl_seconds:
                fpath.unlink()
                deleted += 1
        except OSError as exc:
            logger.warning("Failed to clean up expired Excel file %s: %s", fpath, exc)
    return deleted


def save_temp_excel_file(
    *,
    filename: str,
    content: bytes,
    output_dir: Path,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
) -> Path:
    """Save `.xlsx` bytes into `output_dir` after purging expired files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    cleanup_expired_files(output_dir, ttl_seconds=ttl_seconds)

    safe_name = sanitize_filename(filename)
    stem = Path(safe_name).stem
    unique_name = f"{stem}_{uuid.uuid4().hex[:8]}.xlsx"
    target = (output_dir / unique_name).resolve()
    target.relative_to(output_dir.resolve())  # guard against path traversal
    target.write_bytes(content)
    return target


def handoff_excel_file(
    *,
    filename: str,
    content: bytes,
    token_authorization: str = "",
    output_dir: Optional[Path] = None,
    bot_id: str = "default",
    thread_id: str = "default",
    ttl_seconds: Optional[int] = None,
) -> dict[str, Any]:
    """Deliver generated `.xlsx` bytes via whichever mode PTPM configures in `.env`.

    Supported env configurations (checked in order):
      1. `URL_ECONTRACT_UPLOAD_EXCEL`: POST multipart file to eContract BE using
         the user's Bearer token; expects JSON containing `download_url` / `url` / `data.url`.
      2. `URL_ECONTRACT_EXCEL_PROXY_PATTERN`: Save temporarily to `output_dir` (with TTL
         cleanup) and format the eContract proxy URL using `{bot_id}`, `{thread_id}`, `{filename}`.
      3. Fallback (local/offline dev): Save temporarily to `output_dir` and return local path metadata.
    """
    effective_ttl = ttl_seconds if ttl_seconds is not None else int(os.getenv("EXCEL_EXPORT_TTL_SECONDS", str(DEFAULT_TTL_SECONDS)))
    upload_url = resolve_econtract_api_url("URL_ECONTRACT_UPLOAD_EXCEL")

    if upload_url:
        import requests

        headers = {"Authorization": f"Bearer {token_authorization}"} if token_authorization else {}
        files = {
            "file": (
                sanitize_filename(filename),
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        }
        resp = requests.post(upload_url, headers=headers, files=files, timeout=30)
        if resp.status_code not in (200, 201):
            raise RuntimeError(f"Upload Excel sang eContract thất bại (HTTP {resp.status_code}): {resp.text[:300]}")
        data = resp.json() if resp.text else {}
        nested = data.get("data") if isinstance(data.get("data"), dict) else {}
        download_url = (
            data.get("download_url")
            or data.get("url")
            or nested.get("download_url")
            or nested.get("url")
            or ""
        )
        return {
            "mode": "econtract_upload",
            "filename": sanitize_filename(filename),
            "download_url": download_url,
            "raw_response": data,
        }

    base_dir = output_dir or Path(
        os.getenv("EXCEL_EXPORT_DIR") or (Path(tempfile.gettempdir()) / "econtract_excel_exports")
    )
    saved_path = save_temp_excel_file(
        filename=filename,
        content=content,
        output_dir=base_dir,
        ttl_seconds=effective_ttl,
    )

    proxy_pattern = resolve_econtract_web_url(os.getenv("URL_ECONTRACT_EXCEL_PROXY_PATTERN") or "")
    if proxy_pattern:
        download_url = proxy_pattern.format(
            bot_id=bot_id,
            thread_id=thread_id,
            filename=saved_path.name,
        )
        return {
            "mode": "econtract_proxy",
            "filename": saved_path.name,
            "local_path": str(saved_path),
            "download_url": download_url,
            "ttl_seconds": effective_ttl,
        }

    return {
        "mode": "local_temp",
        "filename": saved_path.name,
        "local_path": str(saved_path),
        "download_url": "",
        "ttl_seconds": effective_ttl,
    }
