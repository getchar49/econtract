---
name: excel-report-export
description: Export statistical contract reports or filtered contract lists to Excel (.xlsx) when explicitly requested by the user, including follow-up requests referencing a previous statistical query in the same conversation.
---

# Excel Report Export Skill

## When to Use

Trigger this skill ONLY when the user explicitly requests exporting to Excel, such as:
- "Xuất file Excel báo cáo thống kê hợp đồng tháng 11/2026"
- "Thống kê các hợp đồng đang xử lý trong tháng 12 và xuất Excel"
- Follow-up from previous turn: "Xuất Excel giúp tôi", "Xuất file báo cáo này ra Excel", "Cho tôi tải file Excel danh sách trên"

Do **NOT** call `export_statistical_report_excel` when the user only asks to view statistics in chat without mentioning Excel/file export.

## Core Rules

1. **Context Carryover (Xuất từ ngữ cảnh trước đó):**
   - If the user asks to export Excel right after a `contract_status_report`, `search_created_contract_information`, or `search_received_contract_information` turn, reuse the exact `report_type` and filter parameters (`start_date`, `end_date`, `status`, `keyword`, `contract_no`, `handler_name`, `name_or_email_customer`) from that previous turn without asking the user to repeat them.
2. **Choose the right `report_type`:**
   - `status_summary`: When exporting quantity summary by status (requires `start_date` and `end_date`).
   - `created_contracts`: When exporting a filtered list of created contracts.
   - `received_contracts`: When exporting a filtered list of received contracts.
3. **Never fabricate URLs:**
   - Always output the exact Markdown link `[filename](url)` returned by `export_statistical_report_excel`.
   - If the tool reports that the eContract download URL is not yet configured, state clearly that the file was generated internally and do not invent a link.
