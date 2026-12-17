---
name: docx-signer-recognition
description: A specialized skill for extracting signer information from uploaded DOCX contract files and suggesting a signing flow. Use this skill when a DOCX file is uploaded and signer identification is needed.
---
# DOCX Signer Recognition Skill

## Purpose

This skill enables the Agent to:

* Read a DOCX contract file uploaded by the user
* Use AI to identify signer names, roles, organisations, and positions
* Match identified names with actual users in the eContract system
* Return structured signer information for eContract to auto-fill the signing flow

## When to Use

Trigger this skill when:

* A DOCX file is uploaded and signer identification is requested
* eContract sends a file for AI analysis
* The user asks to identify signers from a contract document

Example intents:

* "Phân tích file hợp đồng này"
* "Nhận diện người ký trong file DOCX"
* "Ai là người ký trong hợp đồng này?"
* (Triggered automatically when eContract sends a DOCX file for processing)

## Interaction Flow

### Step 1: Receive the file
The user uploads a DOCX file, or eContract sends a file path/URL.

### Step 2: Extract content and identify signers
**Agent:** Call `extract_signer_info_from_docx(file_source=<path_or_url>)`.

The tool will:
1. Read the DOCX file content
2. Return a prompt for you (the Agent) to analyse
3. You then identify signers from the contract text

### Step 3: Match with system users
For each identified signer name, call `search_customers(keyword=<name>)` to find their email and other details in the eContract system.

### Step 4: Return structured result
Compile the results into a structured response:

**Agent:**
"Đã phân tích file hợp đồng. Thông tin người ký nhận diện được:

| # | Họ tên | Vai trò | Đơn vị | Chức vụ | Email |
|---|--------|---------|--------|---------|-------|
| 1 | [Tên] | [Vai trò] | [Đơn vị] | [Chức vụ] | [Email từ search_customers] |
| 2 | ... | ... | ... | ... | ... |

Anh/chị vui lòng kiểm tra và xác nhận thông tin trên."

Additionally, return the JSON format for eContract to consume:
```json
{
  "signers": [
    {
      "name": "...",
      "email": "...",
      "role": "signer",
      "organization": "...",
      "position": "..."
    }
  ]
}
```

## Tools Used

| Tool | Mục đích |
|---|---|
| `extract_signer_info_from_docx` | Đọc DOCX và tạo prompt phân tích |
| `search_customers` | Matching tên với user thực trong hệ thống |

## Important Notes

1. **Luôn matching với search_customers** — Sau khi nhận diện tên từ DOCX, bắt buộc gọi search_customers cho mỗi tên để lấy email chính xác.
2. **Không đoán email** — Nếu search_customers không tìm thấy, ghi rõ "Không tìm thấy trong hệ thống" thay vì tự đoán.
3. **Xử lý nhiều bên** — Hợp đồng thường có bên A và bên B (đôi khi bên C), cần nhận diện tất cả.
4. **Table extraction** — Thông tin người ký thường nằm ở cuối hợp đồng hoặc trong bảng, tool đã hỗ trợ đọc cả tables.

## Fallback

Nếu không đọc được file hoặc không nhận diện được người ký:
"Rất tiếc, tôi không thể nhận diện thông tin người ký từ file này. File có thể không đúng định dạng DOCX hoặc không chứa thông tin người ký rõ ràng. Anh/chị có thể nhập thông tin người ký thủ công."

## Suggested Test Prompts

* Phân tích file hợp đồng [upload file]
* Nhận diện người ký trong file DOCX này
* Ai cần ký trong hợp đồng này?
