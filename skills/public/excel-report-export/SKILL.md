---
name: excel-report-export
description: Export statistical contract reports or filtered contract lists to Excel (.xlsx) when explicitly requested by the user, including follow-up requests referencing a previous statistical query in the same conversation.
---

# Excel Report Export Skill

## When to Use

Trigger this skill ONLY when the user explicitly requests exporting to Excel (e.g., "Xuất Excel báo cáo trạng thái...", "Xuất Excel kết quả vừa rồi"). Do NOT call `export_statistical_report_excel` when the user only asks to view statistics in chat.

## Core Rules

1. **Context Carryover**: When the user asks to export the previous result, reuse the exact `report_type`, organization, and filters from that previous turn. If multiple prior results are ambiguous, ask the user before exporting.
2. **Choose `report_type`**:
   - `status_summary`: Contract status quantity report (`rp-by-status`, max 31 days inclusive). Pass `fetch_child_data` (true if child orgs were included, otherwise false) and `text_search` if used. If > 31 days, ask the user to narrow the date range.
   - `created_contracts`, `received_contracts`, `shared_contracts`, `all_contracts`: Filtered contract lists generated as `.xlsx` (valid for 30 minutes).
3. **Never emit URLs, `fileId`, or internal paths in chat text**: eContract renders the download button automatically from the SSE `excel` payload.
