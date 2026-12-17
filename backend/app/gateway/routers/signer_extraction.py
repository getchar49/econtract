"""Signer Extraction API Router — TN3 system-to-system endpoint.

Provides a dedicated REST endpoint for eContract to send a DOCX file
and receive guaranteed-valid JSON with extracted signer information.

Supports both:
- Legacy mode (no business_context or only organization_name hint)
- Enhanced mode (schema_version="tn3-signing-options-v1" with snapshot_id & participants/recipients)

Endpoint:
    POST /api/extract-signers
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import unicodedata
import zipfile
from typing import Any, Optional

import requests
import urllib3
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["signer-extraction"])


class SignerExtractionRequest(BaseModel):
    """Request body from eContract BE -> AI."""

    model_config = ConfigDict(extra="allow")

    file_url: str = Field(
        ...,
        description="URL to download the DOCX file from eContract storage (or local file path for testing)",
    )
    org_id: Optional[str] = Field(
        default="",
        description="Optional Organisation ID for customer matching",
    )
    token_authorization: Optional[str] = Field(
        default="",
        description="Optional Bearer token for authenticating with eContract APIs",
    )
    schema_version: Optional[str] = Field(default=None)
    snapshot_id: Optional[str] = Field(default=None)
    business_context: Optional[dict[str, Any]] = Field(default=None)


class ExtractedSigner(BaseModel):
    """A single signer identified from the contract document (supports Legacy & Enhanced TN3)."""

    model_config = ConfigDict(extra="allow")

    name: str = Field(..., description="Họ tên đầy đủ")
    email: Optional[str] = Field(default=None, description="Email người ký")
    phone: Optional[str] = Field(default=None, description="Số điện thoại người ký")
    role: Optional[str] = Field(default="signer", description="Vai trò text: signer, reviewer, coordinator")
    organization: Optional[str] = Field(default=None, description="Tên đơn vị/tổ chức")
    position: Optional[str] = Field(default=None, description="Chức vụ")
    party: Optional[str] = Field(default=None, description="Bên tham gia: party_a, party_b, ...")
    confidence: Optional[float] = Field(default=0.95, description="Độ tin cậy 0.0 - 1.0")
    # Enhanced TN3 optional fields (only populated when business_context has schema_version="tn3-signing-options-v1")
    participant_ref: Optional[str] = Field(default=None)
    recipient_ref: Optional[str] = Field(default=None)
    suggested_participant: Optional[dict[str, Any]] = Field(default=None)
    suggested_role: Optional[int] = Field(default=None)
    suggested_ordering: Optional[int] = Field(default=None)
    signing_options: Optional[dict[str, Any]] = Field(default=None)
    evidence: Optional[list[str]] = Field(default=None)
    needsReview: Optional[bool] = Field(default=None)


class SignerExtractionResponse(BaseModel):
    """Guaranteed response schema — strictly adheres to TN3 envelope whitelist."""

    model_config = ConfigDict(extra="allow")

    schema_version: Optional[str] = Field(default=None)
    snapshot_id: Optional[str] = Field(default=None)
    status: str = Field(..., description="Result status: success, no_signers_found, error")
    message: Optional[str] = Field(default=None, description="Human-readable status message")
    signers: list[ExtractedSigner] = Field(default_factory=list, description="List of identified signers")


LLM_EXTRACTION_PROMPT = """Bạn là hệ thống AI chuyên phân tích hợp đồng điện tử (eContract).
Hãy đọc kỹ nội dung hợp đồng dưới đây (bao gồm phần thông tin các bên ở đầu hợp đồng, các bảng thông tin nhân sự/đối tác, và phần đại diện ký tên ở cuối hợp đồng) để trích xuất danh sách tất cả những người đại diện ký kết hoặc người lao động/người nhận.

Trả kết quả dưới dạng JSON hợp lệ theo đúng cấu trúc sau:
{
  "signers": [
    {
      "name": "Họ và tên đầy đủ (KHÔNG kèm danh xưng Ông/Bà/Mr/Ms)",
      "email": "Địa chỉ email nếu có trong văn bản (nếu không có thì để chuỗi rỗng \"\")",
      "phone": "Số điện thoại liên hệ nếu có trong văn bản (nếu không có thì để chuỗi rỗng \"\")",
      "role": "signer",
      "organization": "Tên công ty / đơn vị / tổ chức mà người này đại diện (nếu là cá nhân/người lao động Bên B thì ghi \"Cá nhân\" hoặc để chuỗi rỗng \"\")",
      "position": "Chức vụ hoặc nghề nghiệp cụ thể (ví dụ: Giám đốc, Tổng Giám đốc, Phó Tổng Giám đốc, Người lao động...)",
      "party": "party_a hoặc party_b hoặc party_c",
      "evidence": "Câu hoặc dòng trích dẫn ngắn gọn trong hợp đồng chứng minh người này là đại diện ký kết"
    }
  ]
}

Quy tắc bắt buộc:
1. Trường "name": Chỉ lấy họ tên thật của cá nhân (ví dụ: "Nguyễn Văn An"), tuyệt đối bỏ các từ "Ông", "Bà", "ÔNG / BÀ :", "Anh", "Chị", "Đại diện:" ở đầu tên. Nếu một bên chỉ ghi tên công ty hoặc dấu chấm "......" mà hoàn toàn không có tên người đại diện cụ thể ở cả đầu lẫn cuối hợp đồng thì không tạo bản ghi người ký ảo cho bên đó.
2. Gộp thông tin trùng lặp: Nếu cùng một người vừa xuất hiện ở phần thông tin đầu hợp đồng (có kèm chức vụ, điện thoại, email, tên đơn vị) vừa xuất hiện ở phần chữ ký cuối hợp đồng, hãy gộp chung thành 1 người duy nhất với đầy đủ thông tin nhất.
3. Hợp đồng lao động & Hợp đồng thương mại:
   - Với Hợp đồng lao động: Bên A là Người sử dụng lao động (`party_a`), Bên B là Người lao động (`party_b` - thường nằm ở dòng `ÔNG / BÀ :` trong bảng thông tin và ký ở mục `NGƯỜI LAO ĐỘNG`).
   - Với Hợp đồng thương mại / kinh tế: Bên mua / Bên A là `party_a`, Bên bán / Bên B là `party_b`.
4. Trường "email" và "phone": Nếu trong thông tin của bên đó (Bên A, Bên B...) có ghi Email hoặc Điện thoại liên hệ, hãy gắn vào người đại diện ký của bên đó.
5. Trường "role": Chỉ nhận một trong các giá trị: "signer", "reviewer", "coordinator". Mặc định là "signer".
6. Trường "party": Gán "party_a" cho Bên A (bên thứ nhất / Bên mua / Người sử dụng lao động), "party_b" cho Bên B (bên thứ hai / Bên bán / Người lao động), "party_c" cho Bên C (bên thứ ba, nếu có).
7. Nếu hoàn toàn không tìm thấy người ký nào trong văn bản, trả về: {"signers": []}
8. CHỈ trả về đúng chuỗi JSON, không kèm markdown giải thích.

NỘI DUNG HỢP ĐỒNG:
"""


def _build_candidate_download_urls(url: str) -> list[str]:
    """Build candidate download URLs, automatically adding /service/api/v1/... fallback when Nginx SPA returns HTML for /api/v1/..."""
    candidates: list[str] = []

    # 1. If BE sent https://econtractdev.mobifone.ai/api/v1/... (missing /service prefix required by Nginx gateway),
    # try the /service/api/v1/... URL FIRST or as immediate fallback!
    if "/api/v1/" in url and "/service/api/v1/" not in url:
        service_url = url.replace("/api/v1/", "/service/api/v1/", 1)
        candidates.append(service_url)

    candidates.append(url)

    internal_base = os.getenv("ECONTRACT_INTERNAL_BASE_URL", "").strip()
    if internal_base and "econtractdev.mobifone.ai" in url:
        replaced = re.sub(r"^https?://econtractdev\.mobifone\.ai", internal_base.rstrip("/"), url)
        if replaced not in candidates:
            candidates.append(replaced)
        if "/api/v1/" in replaced and "/service/api/v1/" not in replaced:
            replaced_service = replaced.replace("/api/v1/", "/service/api/v1/", 1)
            if replaced_service not in candidates:
                candidates.append(replaced_service)

    return candidates


def _download_file(url: str, token: str = "") -> str:
    """Download DOCX file from URL to temp location, verifying it is a valid ZIP/DOCX and not an Nginx HTML fallback."""
    headers: dict[str, str] = {
        "Accept": "application/vnd.openxmlformats-officedocument.wordprocessingml.document, application/octet-stream, */*"
    }
    if token and token.strip():
        headers["Authorization"] = f"Bearer {token.strip()}"

    candidate_urls = _build_candidate_download_urls(url)

    for target_url in candidate_urls:
        tmp_path = ""
        try:
            logger.info("[TN3] Downloading DOCX from URL: %s", target_url)
            resp = requests.get(target_url, headers=headers, timeout=15, stream=True, verify=False)
            if resp.status_code in (401, 403) and "Authorization" in headers:
                no_auth_headers = {"Accept": headers["Accept"]}
                resp = requests.get(target_url, headers=no_auth_headers, timeout=15, stream=True, verify=False)

            resp.raise_for_status()
            content_type = (resp.headers.get("Content-Type") or "").lower()

            with tempfile.NamedTemporaryFile(delete=False, suffix=".docx") as tmp:
                tmp_path = tmp.name
                total_bytes = 0
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        tmp.write(chunk)
                        total_bytes += len(chunk)

            # Verify the downloaded file is actually a valid ZIP/DOCX package and NOT Nginx index.html (74094 bytes text/html)
            if "text/html" in content_type or not zipfile.is_zipfile(tmp_path):
                logger.warning(
                    "[TN3] URL %s returned non-DOCX content (Content-Type=%s, bytes=%d). Trying next candidate URL...",
                    target_url,
                    content_type,
                    total_bytes,
                )
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                continue

            logger.info(
                "[TN3] Successfully downloaded valid DOCX (%d bytes, Content-Type=%s) from %s to %s",
                total_bytes,
                content_type,
                target_url,
                tmp_path,
            )
            return tmp_path

        except requests.RequestException as e:
            logger.error("[TN3] Failed to download file from %s: %s", target_url, e)
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    return ""


def _resolve_local_file_path(file_source: str) -> str:
    """Resolve a local path whether it refers to container path or host APP03 path."""
    if os.path.exists(file_source):
        return file_source

    host_prefix = "/u01/projects/econtract_agent/econtract-agentic/"
    if file_source.startswith(host_prefix):
        rel_path = file_source[len(host_prefix):]
        candidates = [
            os.path.join("/app", rel_path),
            os.path.join("/app/backend", rel_path),
            os.path.join("/u01/projects/econtract_agent/econtract-agentic", rel_path),
        ]
        for candidate in candidates:
            if os.path.exists(candidate):
                return candidate

    basename = os.path.basename(file_source)
    for folder in ("/tmp", "/app", "/app/logs"):
        candidate = os.path.join(folder, basename)
        if os.path.exists(candidate):
            return candidate

    return ""


def _extract_table_lines(table: Any) -> list[str]:
    """Extract formatted lines from a docx Table, handling merged cells and multi-line cells."""
    lines: list[str] = []
    for row in table.rows:
        seen_tcs = set()
        cell_texts: list[str] = []
        for cell in row.cells:
            tc_id = id(cell._tc)
            if tc_id in seen_tcs:
                continue
            seen_tcs.add(tc_id)
            cell_lines = [line.strip() for line in cell.text.splitlines() if line.strip()]
            for nested_table in getattr(cell, "tables", []):
                cell_lines.extend(_extract_table_lines(nested_table))
            if cell_lines:
                joined_cell = " ; ".join(cell_lines)
                cell_texts.append(f"[Cột {len(cell_texts) + 1}] {joined_cell}")
        if cell_texts:
            lines.append(" | ".join(cell_texts))
    return lines


def _read_docx(file_path: str) -> str:
    """Extract text from DOCX file, preserving document order of paragraphs and tables."""
    try:
        from docx import Document
        from docx.oxml.table import CT_Tbl
        from docx.oxml.text.paragraph import CT_P
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError:
        logger.error("python-docx not installed")
        return ""

    try:
        doc = Document(file_path)
        parts: list[str] = []

        if doc.element is not None and doc.element.body is not None:
            for child in doc.element.body.iterchildren():
                if isinstance(child, CT_P):
                    para = Paragraph(child, doc)
                    text = para.text.strip()
                    if text:
                        parts.append(text)
                elif isinstance(child, CT_Tbl):
                    table = Table(child, doc)
                    table_lines = _extract_table_lines(table)
                    if table_lines:
                        parts.append("--- BẢNG TRONG HỢP ĐỒNG ---")
                        parts.extend(table_lines)
                        parts.append("--- KẾT THÚC BẢNG ---")
        else:
            parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                parts.extend(_extract_table_lines(table))

        return "\n".join(parts)
    except Exception as e:
        logger.error("Failed to read DOCX (%s): %s", file_path, e)
        return ""


def _clean_signer_name(raw_name: str) -> str:
    if not raw_name:
        return ""
    name = raw_name.strip()
    name = re.sub(
        r"^(ông\s*/\s*bà\s*:?|ông|bà|anh|chị|mr\.?|ms\.?|mrs\.?|đại diện\s*:?)\s+",
        "",
        name,
        flags=re.IGNORECASE,
    ).strip()
    return re.sub(r"\s+", " ", name)[:63]


def _normalize_compare_text(text: str) -> str:
    if not text:
        return ""
    norm = unicodedata.normalize("NFD", text.lower())
    norm = "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")
    norm = norm.replace("đ", "d")
    return re.sub(r"[^a-z0-9]+", " ", norm).strip()


def _is_personal_organization(org_norm: str) -> bool:
    """Return True when normalized organization text represents an individual rather than a legal entity."""
    return org_norm in (
        "",
        "ca nhan",
        "nguoi lao dong",
        "ben b ca nhan",
        "khach hang ca nhan",
    )


def _is_org_name_match(p_name_norm: str, signer_org_norm: str) -> bool:
    """Check whether a snapshot participant name and an extracted signer organization refer to the same entity."""
    if not p_name_norm or _is_personal_organization(signer_org_norm):
        return False
    return (
        p_name_norm in signer_org_norm
        or signer_org_norm in p_name_norm
        or ("mobifone" in p_name_norm and "mobifone" in signer_org_norm)
    )


def _parse_llm_json(raw_text: str) -> list[dict]:
    if not raw_text:
        return []
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
    if "```" in cleaned:
        fence_match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.DOTALL | re.IGNORECASE)
        if fence_match:
            cleaned = fence_match.group(1).strip()

    obj_start = cleaned.find("{")
    obj_end = cleaned.rfind("}")
    if obj_start != -1 and obj_end != -1 and obj_end > obj_start:
        try:
            data = json.loads(cleaned[obj_start : obj_end + 1])
            if isinstance(data, dict) and isinstance(data.get("signers"), list):
                return [s for s in data["signers"] if isinstance(s, dict)]
        except json.JSONDecodeError:
            pass

    arr_start = cleaned.find("[")
    arr_end = cleaned.rfind("]")
    if arr_start != -1 and arr_end != -1 and arr_end > arr_start:
        try:
            data = json.loads(cleaned[arr_start : arr_end + 1])
            if isinstance(data, list):
                return [s for s in data if isinstance(s, dict)]
        except json.JSONDecodeError:
            pass

    logger.error("Failed to parse JSON from LLM output: %s", raw_text[:500])
    return []


def _truncate_contract_content(content: str, max_chars: int = 20000) -> str:
    if len(content) <= max_chars:
        return content
    return (
        content[:12000]
        + "\n\n[... phần điều khoản giữa hợp đồng đã được rút gọn ...]\n\n"
        + content[-8000:]
    )


def _call_llm_for_signers(content: str) -> list[dict]:
    prompt = LLM_EXTRACTION_PROMPT + _truncate_contract_content(content)

    try:
        from deerflow.models import create_chat_model

        model = create_chat_model(name=None, thinking_enabled=False)
        response = model.invoke(prompt)
        raw_content = getattr(response, "content", "")
        if isinstance(raw_content, list):
            raw_text = "\n".join(
                block.get("text", "") if isinstance(block, dict) else str(block)
                for block in raw_content
            )
        else:
            raw_text = str(raw_content or "")
        return _parse_llm_json(raw_text)
    except Exception as e:
        logger.warning("create_chat_model failed, falling back to OpenAI client: %s", e)

    try:
        from deerflow.config import get_app_config
        from openai import OpenAI

        config = get_app_config()
        models = getattr(config, "models", None) or []
        if not models:
            return []
        model_cfg = models[0]
        model_dict = model_cfg.model_dump() if hasattr(model_cfg, "model_dump") else (
            model_cfg if isinstance(model_cfg, dict) else vars(model_cfg)
        )
        client = OpenAI(
            base_url=model_dict.get("base_url") or model_dict.get("api_base") or "",
            api_key=model_dict.get("api_key") or "not-needed",
        )
        resp = client.chat.completions.create(
            model=model_dict.get("model", ""),
            messages=[{"role": "user", "content": prompt}],
            max_tokens=model_dict.get("max_tokens", 4096),
            temperature=0.1,
        )
        return _parse_llm_json(resp.choices[0].message.content or "")
    except Exception as e:
        logger.error("Fallback LLM call failed: %s", e, exc_info=True)
        return []


def _enrich_with_enhanced_context(
    signer_obj: ExtractedSigner,
    raw_signer: dict[str, Any],
    idx: int,
    business_context: Optional[dict[str, Any]],
    used_recipient_refs: set[str],
    participant_ordering_counts: Optional[dict[str, int]] = None,
    explicit_name_matched_parties: Optional[dict[int, str]] = None,
) -> None:
    """Populate Enhanced TN3 fields strictly within snapshot constraints when schema_version is active."""
    if not isinstance(business_context, dict):
        return
    if business_context.get("schema_version") != "tn3-signing-options-v1":
        return

    participants = business_context.get("participants")
    if not isinstance(participants, list):
        participants = []

    raw_ev = str(raw_signer.get("evidence") or "").strip()
    if not raw_ev:
        org_label = signer_obj.organization or "hợp đồng"
        raw_ev = f"{signer_obj.name} ({signer_obj.position or 'Người ký'}) đại diện {org_label} ký hợp đồng."
    evidence_list = [raw_ev[:1900]]
    signer_obj.evidence = evidence_list

    role_map = {"coordinator": 1, "reviewer": 2, "signer": 3}
    target_role_num = role_map.get((signer_obj.role or "signer").lower(), 3)

    signer_org_norm = _normalize_compare_text(signer_obj.organization or "")
    is_personal = _is_personal_organization(signer_org_norm)
    signer_name_norm = _normalize_compare_text(signer_obj.name or "")

    matched_p: Optional[dict[str, Any]] = None

    if is_personal:
        # Personal signer (type=3): only match an existing snapshot participant if it is also personal (type == 3)
        for p in participants:
            if not isinstance(p, dict) or p.get("type") != 3:
                continue
            p_name_norm = _normalize_compare_text(str(p.get("name") or ""))
            if not p_name_norm or p_name_norm == signer_name_norm:
                matched_p = p
                break
    else:
        # Step 1: Match organization participant by name similarity / shared brand keyword
        for p in participants:
            if not isinstance(p, dict) or p.get("type") == 3:
                continue
            p_name_norm = _normalize_compare_text(str(p.get("name") or ""))
            if _is_org_name_match(p_name_norm, signer_org_norm):
                matched_p = p
                break

        # Step 2: Fallback by party role ONLY when the target snapshot participant is an organization
        # and has not already been explicitly claimed by a different party's organization name.
        if matched_p is None:
            candidate_idx: Optional[int] = None
            if signer_obj.party == "party_a" and len(participants) >= 1:
                candidate_idx = 0
            elif signer_obj.party == "party_b" and len(participants) >= 2:
                candidate_idx = 1
            elif not signer_obj.party and idx < len(participants):
                candidate_idx = idx

            if candidate_idx is not None and isinstance(participants[candidate_idx], dict):
                cand_p = participants[candidate_idx]
                cand_type = cand_p.get("type", 1)
                claimed_party = (
                    explicit_name_matched_parties.get(candidate_idx)
                    if isinstance(explicit_name_matched_parties, dict)
                    else None
                )
                if cand_type != 3 and (not claimed_party or claimed_party == signer_obj.party):
                    matched_p = cand_p

    if matched_p is not None and matched_p.get("participant_ref"):
        p_ref = str(matched_p["participant_ref"])
        signer_obj.participant_ref = p_ref
        signer_obj.suggested_role = target_role_num

        p_recipients = matched_p.get("recipients") if isinstance(matched_p.get("recipients"), list) else []
        chosen_r: Optional[dict[str, Any]] = None
        for r in p_recipients:
            if not isinstance(r, dict):
                continue
            r_ref = str(r.get("recipient_ref") or "")
            r_role = int(r.get("role") or 3)
            if r_ref and r_ref not in used_recipient_refs and r_role == target_role_num:
                chosen_r = r
                used_recipient_refs.add(r_ref)
                break

        if chosen_r is not None:
            signer_obj.recipient_ref = str(chosen_r["recipient_ref"])
            order_val = int(chosen_r.get("ordering") or 1)
            signer_obj.suggested_ordering = order_val
            if isinstance(participant_ordering_counts, dict):
                participant_ordering_counts[p_ref] = max(participant_ordering_counts.get(p_ref, 0), order_val)
        else:
            if isinstance(participant_ordering_counts, dict):
                next_order = participant_ordering_counts.get(p_ref, len(p_recipients)) + 1
                participant_ordering_counts[p_ref] = next_order
            else:
                next_order = len(p_recipients) + 1
            signer_obj.suggested_ordering = next_order

        signer_obj.needsReview = False
    else:
        if is_personal:
            signer_obj.organization = None
            signer_obj.suggested_participant = {
                "name": signer_obj.name,
                "type": 3,
            }
        else:
            signer_obj.suggested_participant = {
                "name": (signer_obj.organization or signer_obj.name)[:255],
                "type": 2,
            }
        signer_obj.suggested_role = target_role_num
        signer_obj.suggested_ordering = 1
        signer_obj.needsReview = False


def _match_signers_with_customers(
    signers: list[dict],
    org_id: str = "",
    token: str = "",
    business_context: Optional[dict[str, Any]] = None,
) -> list[ExtractedSigner]:
    url = os.getenv("URL_SEARCH_CUSTOMERS", "").strip()
    results: list[ExtractedSigner] = []
    used_recipient_refs: set[str] = set()
    participant_ordering_counts: dict[str, int] = {}

    # Pre-scan which snapshot participant indices have an explicit organization name match with a specific party.
    # This prevents positional fallback (e.g. party_a -> participants[0]) from hijacking a participant
    # that actually belongs to party_b by explicit name (e.g. when MobiFone is Party B / Vendor).
    explicit_name_matched_parties: dict[int, str] = {}
    participants = (
        business_context.get("participants")
        if isinstance(business_context, dict) and isinstance(business_context.get("participants"), list)
        else []
    )
    for raw_s in signers[:20]:
        s_org_norm = _normalize_compare_text(str(raw_s.get("organization") or ""))
        s_party = str(raw_s.get("party") or "").strip()
        if not s_party or _is_personal_organization(s_org_norm):
            continue
        for p_idx, p in enumerate(participants):
            if not isinstance(p, dict) or p.get("type") == 3:
                continue
            p_name_norm = _normalize_compare_text(str(p.get("name") or ""))
            if _is_org_name_match(p_name_norm, s_org_norm) and p_idx not in explicit_name_matched_parties:
                explicit_name_matched_parties[p_idx] = s_party

    for idx, signer in enumerate(signers[:20]):
        name = _clean_signer_name(str(signer.get("name") or ""))
        if not name:
            continue

        email = str(signer.get("email") or "").strip().lower()
        phone = re.sub(r"[\s().-]+", "", str(signer.get("phone") or "").strip())
        role = str(signer.get("role") or "signer").strip().lower()
        if role not in ("signer", "reviewer", "coordinator"):
            role = "signer"
        organization = str(signer.get("organization") or "").strip()
        position = str(signer.get("position") or "").strip()
        party = str(signer.get("party") or "").strip()

        if url and token and org_id and (not email or not phone):
            try:
                resp = requests.get(
                    url,
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                    params={"org_id": org_id, "keyword": name},
                    timeout=10,
                    verify=False,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    customers = data if isinstance(data, list) else data.get("data", data.get("entities", []))
                    if isinstance(customers, list) and customers:
                        best_match = customers[0]
                        for c in customers:
                            c_name = str(c.get("name") or c.get("fullName") or "").strip()
                            if c_name.lower() == name.lower():
                                best_match = c
                                break
                        if not email:
                            email = str(best_match.get("email") or "").strip().lower()
                        if not phone:
                            phone = re.sub(r"[\s().-]+", "", str(best_match.get("phone") or "").strip())
            except requests.RequestException as e:
                logger.warning("Customer search failed for '%s': %s", name, e)

        signer_obj = ExtractedSigner(
            name=name,
            email=email or "",
            phone=phone or "",
            role=role,
            organization=organization or "",
            position=position or "",
            party=party or "",
            confidence=0.95,
        )

        _enrich_with_enhanced_context(
            signer_obj=signer_obj,
            raw_signer=signer,
            idx=idx,
            business_context=business_context,
            used_recipient_refs=used_recipient_refs,
            participant_ordering_counts=participant_ordering_counts,
            explicit_name_matched_parties=explicit_name_matched_parties,
        )

        results.append(signer_obj)

    return results


@router.post(
    "/extract-signers",
    response_model=SignerExtractionResponse,
    response_model_exclude_none=True,
    summary="Nhận diện người ký từ file DOCX",
)
async def extract_signers(req: SignerExtractionRequest) -> SignerExtractionResponse:
    temp_file = ""
    is_temp = False

    b_ctx = req.business_context if isinstance(req.business_context, dict) else None
    effective_schema_version = req.schema_version or (b_ctx.get("schema_version") if b_ctx else None)
    effective_snapshot_id = req.snapshot_id or (b_ctx.get("snapshot_id") if b_ctx else None)

    try:
        payload_dump = req.model_dump() if hasattr(req, "model_dump") else req.dict()
        logger.info(
            "[TN3] Incoming request /api/extract-signers: %s",
            json.dumps(payload_dump, ensure_ascii=False, default=str),
        )

        file_source = (req.file_url or "").strip()
        if not file_source:
            return SignerExtractionResponse(
                schema_version=effective_schema_version,
                snapshot_id=effective_snapshot_id,
                status="error",
                signers=[],
                message="Thiếu đường dẫn file_url.",
            )

        if file_source.startswith("http://") or file_source.startswith("https://"):
            temp_file = _download_file(file_source, req.token_authorization or "")
            is_temp = True
            if not temp_file:
                return SignerExtractionResponse(
                    schema_version=effective_schema_version,
                    snapshot_id=effective_snapshot_id,
                    status="error",
                    signers=[],
                    message="Không thể tải file từ URL đã cung cấp.",
                )
            target_path = temp_file
        else:
            target_path = _resolve_local_file_path(file_source)
            if not target_path:
                return SignerExtractionResponse(
                    schema_version=effective_schema_version,
                    snapshot_id=effective_snapshot_id,
                    status="error",
                    signers=[],
                    message="Không thể tải file từ URL đã cung cấp.",
                )

        content = _read_docx(target_path)
        if not content or len(content.strip()) < 20:
            logger.error("[TN3] Failed to read DOCX or content too short from %s", target_path)
            return SignerExtractionResponse(
                schema_version=effective_schema_version,
                snapshot_id=effective_snapshot_id,
                status="error",
                signers=[],
                message="Không thể đọc nội dung file DOCX hoặc file quá ngắn.",
            )

        raw_signers = _call_llm_for_signers(content)
        if not raw_signers:
            return SignerExtractionResponse(
                schema_version=effective_schema_version,
                snapshot_id=effective_snapshot_id,
                status="success",
                signers=[],
                message="Không nhận diện được thông tin người ký trong file.",
            )

        matched_signers = _match_signers_with_customers(
            raw_signers,
            org_id=req.org_id or "",
            token=req.token_authorization or "",
            business_context=b_ctx,
        )

        resp_obj = SignerExtractionResponse(
            schema_version=effective_schema_version,
            snapshot_id=effective_snapshot_id,
            status="success",
            signers=matched_signers,
            message=f"Nhận diện được {len(matched_signers)} người ký.",
        )
        logger.info(
            "[TN3] Returning response /api/extract-signers: %s",
            json.dumps(
                resp_obj.model_dump(exclude_none=True)
                if hasattr(resp_obj, "model_dump")
                else resp_obj.dict(exclude_none=True),
                ensure_ascii=False,
            ),
        )
        return resp_obj

    except Exception as e:
        logger.exception("[TN3] Unexpected error in extract_signers: %s", e)
        return SignerExtractionResponse(
            schema_version=effective_schema_version,
            snapshot_id=effective_snapshot_id,
            status="error",
            signers=[],
            message=f"Lỗi hệ thống: {str(e)}",
        )

    finally:
        if is_temp and temp_file and os.path.exists(temp_file):
            try:
                os.unlink(temp_file)
            except OSError:
                pass