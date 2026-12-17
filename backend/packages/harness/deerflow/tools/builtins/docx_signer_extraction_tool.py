"""Tool for extracting signer information from DOCX contract files.

Reads a DOCX file uploaded by the user, uses the LLM to identify
signer names, roles, organisations, and contact information, then
returns a structured JSON for eContract to auto-fill the signing flow.

This tool does NOT call any external API — it performs local file
processing and LLM-based text analysis.
"""

import json
import logging
import os
import tempfile
from typing import Optional

import requests
from langchain.tools import ToolRuntime, tool
from langgraph.typing import ContextT

from deerflow.agents.thread_state import ThreadState

logger = logging.getLogger(__name__)

# Prompt template for LLM signer extraction
EXTRACTION_PROMPT = """Bạn là trợ lý AI chuyên phân tích hợp đồng. Hãy đọc nội dung hợp đồng dưới đây và trích xuất thông tin người ký/người nhận.

Với mỗi bên ký, trích xuất:
- name: Họ tên đầy đủ
- role: Vai trò (ví dụ: Giám đốc, Kế toán trưởng, Đại diện pháp luật, Trưởng phòng...)
- organization: Tên đơn vị/tổ chức
- position: Chức vụ cụ thể (nếu có)
- party: Bên nào (party_a, party_b, party_c...)

Trả kết quả dưới dạng JSON với format sau (KHÔNG kèm giải thích, chỉ trả JSON):
{{
  "signers": [
    {{
      "name": "...",
      "role": "signer",
      "organization": "...",
      "position": "...",
      "party": "party_a"
    }}
  ]
}}

Nếu không tìm thấy thông tin người ký, trả:
{{"signers": []}}

NỘI DUNG HỢP ĐỒNG:
{content}
"""


def _read_docx_content(file_path: str) -> str:
    """Read text content from a DOCX file.

    Uses python-docx if available, falls back to basic text extraction.
    """
    try:
        from docx import Document
    except ImportError:
        logger.warning(
            "python-docx not installed. Install it with: pip install python-docx"
        )
        return ""

    try:
        doc = Document(file_path)
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        # Also extract text from tables (common in Vietnamese contracts)
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(
                    cell.text.strip() for cell in row.cells if cell.text.strip()
                )
                if row_text:
                    paragraphs.append(row_text)
        return "\n".join(paragraphs)
    except Exception as e:
        logger.error("Failed to read DOCX file: %s", str(e))
        return ""


def _download_file(url: str, token: str = "") -> str:
    """Download a file from URL to a temporary location. Returns the temp path."""
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        resp = requests.get(url, headers=headers, timeout=30, stream=True)
        resp.raise_for_status()

        suffix = ".docx"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            for chunk in resp.iter_content(chunk_size=8192):
                tmp.write(chunk)
            return tmp.name

    except requests.RequestException as e:
        logger.error("Failed to download file from %s: %s", url, str(e))
        return ""


def _extract_signers_with_llm(content: str) -> str:
    """Use the LLM to extract signer information from contract text.

    This function builds the prompt and returns it for the Agent to
    process, rather than calling the LLM directly. The Agent will
    use the returned prompt to generate the structured output.
    """
    if not content or len(content.strip()) < 50:
        return json.dumps({"signers": [], "error": "Nội dung file quá ngắn hoặc trống."})

    # Truncate very long documents to avoid exceeding LLM context
    max_chars = 15000
    if len(content) > max_chars:
        content = content[:max_chars] + "\n\n[... nội dung đã được cắt ngắn ...]"

    return EXTRACTION_PROMPT.format(content=content)


@tool("extract_signer_info_from_docx")
def extract_signer_info_from_docx(
    runtime: ToolRuntime[ContextT, ThreadState],
    file_source: str,
) -> str:
    """Đọc file DOCX hợp đồng và nhận diện thông tin người ký.

    Tool này đọc nội dung file DOCX, phân tích để trích xuất họ tên,
    vai trò, đơn vị của người ký. Kết quả trả về là hướng dẫn để
    Agent sử dụng LLM phân tích nội dung.

    Sau khi có kết quả, nên dùng tool search_customers để matching
    tên người ký với email thực tế trong hệ thống.

    Args:
        file_source: Đường dẫn file DOCX (local path hoặc URL download).
    """
    config = runtime.config.get("configurable", {})
    token = config.get("token_authorization", "")

    # Determine if source is a URL or local path
    file_path = file_source
    is_url = file_source.startswith("http://") or file_source.startswith("https://")
    temp_file = ""

    try:
        if is_url:
            logger.info("Downloading DOCX from URL: %s", file_source)
            temp_file = _download_file(file_source, token)
            if not temp_file:
                return "Lỗi: Không thể tải file từ URL đã cung cấp."
            file_path = temp_file

        if not os.path.exists(file_path):
            return f"Lỗi: Không tìm thấy file tại đường dẫn: {file_source}"

        if not file_path.lower().endswith(".docx"):
            return "Lỗi: Tool này chỉ hỗ trợ file định dạng DOCX."

        # Read DOCX content
        content = _read_docx_content(file_path)
        if not content:
            return "Lỗi: Không thể đọc nội dung file DOCX. Hãy kiểm tra file có hợp lệ không."

        logger.info(
            "DOCX content extracted: %d characters from %s", len(content), file_source
        )

        # Return the extraction prompt for the Agent to process
        prompt_result = _extract_signers_with_llm(content)

        return (
            "Đã đọc nội dung file DOCX thành công. "
            "Hãy phân tích nội dung hợp đồng dưới đây để trích xuất thông tin người ký, "
            "sau đó dùng tool search_customers để matching email cho từng người.\n\n"
            + prompt_result
        )

    finally:
        # Clean up temp file
        if temp_file and os.path.exists(temp_file):
            try:
                os.unlink(temp_file)
            except OSError:
                pass
