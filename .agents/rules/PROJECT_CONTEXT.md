# eContract Agentic — Project Context (Persistent Knowledge)

> Cập nhật lần cuối: 2026-10-02

## Tổng quan dự án

**eContract Agentic** là hệ thống AI Agent hỗ trợ quản lý hợp đồng điện tử, xây dựng trên nền DeerFlow (LangGraph + FastAPI). Dự án phối hợp với bên **PTPM (Phát triển phần mềm)** — team phát triển hệ thống eContract chính.

### Thông tin repo & server

| Mục | Giá trị |
|---|---|
| GitHub | https://github.com/getchar49/econtract.git (branch: master) |
| GitLab nội bộ | https://gitlab.mobifone.vn/trung-tam-cntt/phong-big-data/research/econtract-agentic.git (branch: main) |
| Server deploy | `10.0.128.20` |
| Thư mục trên server | `/u01/projects/econtract_agent/econtract-agentic` |
| Docker container | `econtract-agentic-gateway` |
| Docker compose file | `docker/docker-compose-gateway.yaml` |
| Docker image | `buihau/deer-flow-gateway:latest` |
| Port | 8010 (host) → 8001 (container) |
| Proxy | `http://10.39.152.30:3128` |

### LLM Server

| Mục | Giá trị |
|---|---|
| Server | H100 nội bộ qua OpenShift |
| API URL | `http://route-successive-falcon-tt3-gpth-aiagent.apps.cloudgpu.mbf.vn/v1` |
| Model ID | `google/gemma-4-26B-A4B-it` |
| Engine | vLLM 0.24.0 |
| Auth | Không cần (dummy API key) |
| Compatible | OpenAI API format (`/v1/chat/completions`) |

### Deploy flow

Code backend được **mount volume** vào container (`../backend:/app/backend`), skills cũng mount (`../skills:/app/skills:ro`). Nghĩa là:
1. Pull code mới (git pull) → code tự cập nhật trong container
2. Container có `--reload` flag → tự restart khi file thay đổi
3. Chỉ cần `docker restart econtract-agentic-gateway` nếu cần

Nếu cần rebuild image (thêm dependency): `docker compose -f docker/docker-compose-gateway.yaml up -d --build`

### Workspace local

`e:\uriL1864\project\econtract-agentic-main`

## Phase 1 — ĐÃ HOÀN THÀNH

| Tính năng | Tool/Skill | File |
|---|---|---|
| Hướng dẫn tạo HĐ | Skill + Script | `skills/public/contract-creation-guidance/` |
| Tìm kiếm HĐ đã tạo | `search_created_contract_information` | `search_contract_information_tool.py` |
| Tìm kiếm HĐ đã nhận | `search_received_contract_information` | `search_contract_information_tool.py` |
| Báo cáo trạng thái | `contract_status_report` | `contract_status_report_tool.py` |

Tools đăng ký: `tools/tools.py` → `BUILTIN_TOOLS`

## Phase 2 — ĐANG TRIỂN KHAI

### Tính năng 1: Quản lý mẫu email tổ chức

**API thực tế từ PTPM:**
1. `GET /api/v1/notification/get-template-email?keyword=` — Mẫu gốc (name, mailTemplate, templateVariables)
2. `GET /api/v1/notification/list-org-message` — Danh sách mẫu tùy chỉnh tổ chức
3. `GET /api/v1/notification/org-message/{id}` — Chi tiết mẫu tùy chỉnh
4. `POST /api/v1/notification/create-org-message` — Tạo mẫu (body: code, name, mailTemplate)
5. `PUT /api/v1/notification/update-org-message/{id}` — Cập nhật (body: name, mailTemplate)
6. **Chưa có** API lưu draft email theo HĐ

**Quyết định:** CRUD mẫu email (không soạn draft cho HĐ cụ thể).

### Tính năng 2: Tra cứu tiến độ ký kết

**API thực tế:** `GET /api/v1/contracts/bpmn-flow/{contract_id}` — recipients + trạng thái. Phải tự tính tiến độ %.
**Không có:** API tra cứu đối tác riêng (nằm trong bpmn-flow), audit log.

### Tính năng 3: Nhận diện DOCX & gợi ý luồng ký

**API thực tế:** `GET /api/v1/customers/search` (org_id, keyword).
**Không có** API suggest-signing-flow → AI trả JSON, eContract tự fill.

### Thứ tự triển khai: TN2 → TN1 → TN3

### Files cần tạo (Phase 2)

- `email_template_tool.py` ✅
- `signing_progress_tool.py` ✅
- `docx_signer_extraction_tool.py` ✅
- `customer_search_tool.py` ✅
- `skills/public/email-template-management/SKILL.md` ✅
- `skills/public/docx-signer-recognition/SKILL.md` ✅
- `routers/signer_extraction.py` ✅ TN3 API endpoint (POST /api/extract-signers)
- `__init__.py`, `tools.py`, `.env.example`, `pyproject.toml`, `app.py` ✅ Đã cập nhật

### Server config hiện tại

- LLM đang dùng: **Azure GPT-4o** (không phải H100)
- Checkpointer: PostgreSQL (`10.0.0.18:8002/econtract_agent`)
- Summarization: enabled, trigger 15564 tokens
- Memory: enabled

## Lưu ý quan trọng

- Không test được API trên máy local (firewall). Deploy lên server mới test.
- **API PTPM đang tạm treo** (server cho bên khác mượn) — tool gọi API PTPM sẽ lỗi kết nối, đây là bình thường.
- Code sạch, tổ chức rõ ràng cho dev mới phụ code.
- File kichban.xlsx (sheet "eContract phase 2") chứa API thực tế từ PTPM.
- File implementation_plan.md chứa kế hoạch ban đầu.
- TN3 API endpoint có Swagger docs tại `/docs` sau khi deploy.
