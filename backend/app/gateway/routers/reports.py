from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, Response
from fastapi.responses import JSONResponse

from deerflow.tools.builtins.excel_export_service import (
    ReportFileError,
    XLSX_CONTENT_TYPE,
    serve_report_file,
)

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/files/{file_id}")
def download_report_file(
    file_id: str,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> Response:
    try:
        xlsx_bytes, headers = serve_report_file(
            file_id=file_id,
            authorization_header=authorization or "",
        )
    except ReportFileError as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers={"Cache-Control": "no-store"},
        )

    return Response(
        content=xlsx_bytes,
        status_code=200,
        media_type=XLSX_CONTENT_TYPE,
        headers=headers,
    )
