# Phân tích & Kế hoạch Triển khai eContract Agentic - Phase 2

## Tổng quan hiện trạng

Hệ thống eContract Agentic hiện tại đã có **3 tính năng (Phase 1)**:

| # | Tính năng Phase 1 | Cách hoạt động |
|---|---|---|
| 1 | Hướng dẫn tạo hợp đồng | Skill + Script Python trả hướng dẫn tĩnh |
| 2 | Tìm kiếm hợp đồng | Tool gọi API eContract (`search_created_contract_information`, `search_received_contract_information`) |
| 3 | Báo cáo trạng thái hợp đồng | Tool gọi API eContract (`contract_status_report`) |

**Kiến trúc hiện tại:**
- Backend: DeerFlow-based Python (LangGraph + FastAPI Gateway)
- Frontend: Next.js
- Agent gọi eContract API thông qua `token_authorization` (Bearer token của user eContract) truyền từ frontend
- Xác thực quyền truy cập: Dựa hoàn toàn vào token người dùng eContract + `org_id`

---

## Phase 2 — 3 Tính năng mới cần triển khai

---

### 🔷 Tính năng 1: Tạo bản nháp / cải thiện nội dung email

**Nghiệp vụ:** Tạo bản nháp hoặc cải thiện nội dung email; không tự động gửi email, dựa trên các mẫu form đã có trong hệ thống eContract.

#### Phân tích chi tiết

AI Agent cần:
1. **Lấy danh sách mẫu email** đang có trong eContract (ví dụ: mẫu email thông báo ký, nhắc ký, mời ký, thông báo hoàn thành, thông báo từ chối...)
2. **Tạo nội dung email nháp** dựa trên mẫu đó + ngữ cảnh hợp đồng cụ thể
3. **Cải thiện nội dung email** do người dùng nhập (chỉnh sửa giọng văn, hoàn thiện câu chữ, bổ sung thông tin)
4. **Trả về bản nháp** để người dùng xem trước — **KHÔNG tự động gửi**

#### Mô tả API dự kiến mà phía AI cần có (yêu cầu bên PTPM)

> **API 1.1: Lấy danh sách mẫu email (Email Templates)**
> ```
> GET /api/v1/email-templates
> Headers: Authorization: Bearer {token}
> Query params: 
>   - org_id: string (ID tổ chức)
>   - type?: string (loại mẫu: notification/reminder/invitation/completion/rejection)
> Response:
> {
>   "templates": [
>     {
>       "id": "tpl_001",
>       "name": "Mẫu email thông báo ký hợp đồng",
>       "type": "notification",
>       "subject_template": "Thông báo ký hợp đồng {{contract_name}}",
>       "body_template": "Kính gửi {{recipient_name}},\n\nHợp đồng {{contract_name}} (mã: {{contract_code}}) cần được ký bởi {{signer_name}} trước ngày {{deadline}}...",
>       "available_variables": ["contract_name", "contract_code", "recipient_name", "signer_name", "deadline", "org_name", "contract_link"],
>       "category": "signing_flow"
>     }
>   ]
> }
> ```

> **API 1.2: Lấy chi tiết mẫu email theo ID**
> ```
> GET /api/v1/email-templates/{template_id}
> Headers: Authorization: Bearer {token}
> Response:
> {
>   "id": "tpl_001",
>   "name": "Mẫu email thông báo ký hợp đồng",
>   "subject_template": "...",
>   "body_template": "...",
>   "available_variables": [...],
>   "sample_data": {
>     "contract_name": "Hợp đồng lao động ABC",
>     "signer_name": "Nguyễn Văn A"
>   }
> }
> ```

> **API 1.3: Lưu bản nháp email (Draft)**
> ```
> POST /api/v1/email-drafts
> Headers: Authorization: Bearer {token}
> Body:
> {
>   "template_id": "tpl_001",
>   "contract_id": "393113",
>   "subject": "Thông báo ký hợp đồng lao động ABC",
>   "body": "Kính gửi anh Nguyễn Văn A,...",
>   "recipients": ["nguyenvana@mobifone.vn"],
>   "cc": ["hr@mobifone.vn"],
>   "org_id": "123"
> }
> Response:
> {
>   "draft_id": "draft_001",
>   "status": "saved",
>   "preview_url": "https://econtractdev.mobifone.ai/email/draft/draft_001"
> }
> ```

> [!IMPORTANT]
> **Nếu bên PTPM chưa có sẵn API email template:** Có thể thay thế bằng cách PTPM cung cấp file JSON/YAML chứa danh sách mẫu email để phía AI hardcode vào hệ thống (tương tự cách `get_guidance.py` đang hoạt động ở Phase 1). Trong trường hợp này, phía AI sẽ tự generate email dựa trên mẫu tĩnh + ngữ cảnh hợp đồng, và trả kết quả qua chat cho người dùng copy/paste — không cần API lưu draft.

---

### 🔷 Tính năng 2: Tra cứu trạng thái, tiến độ ký kết và thông tin liên quan

**Nghiệp vụ:** Hỗ trợ tra cứu trạng thái, tiến độ ký kết và thông tin liên quan tới khách hàng, nhà cung cấp, đối tác theo đúng quyền truy cập.

#### Phân tích chi tiết

Hệ thống **đã có một phần** ở Phase 1:
- `search_created_contract_information`: Tìm hợp đồng đã tạo (trả về trạng thái chung)
- `search_received_contract_information`: Tìm hợp đồng đã nhận
- `contract_status_report`: Thống kê số lượng theo trạng thái

**Thiếu ở Phase 1 và cần bổ sung:**
1. **Chi tiết tiến độ ký** của từng hợp đồng cụ thể (ai đã ký, ai chưa ký, ai đang chờ)
2. **Thông tin đối tác/nhà cung cấp/khách hàng** liên quan tới hợp đồng
3. **Lịch sử xử lý** (audit trail) của hợp đồng

#### Mô tả API dự kiến mà phía AI cần có (yêu cầu bên PTPM)

> **API 2.1: Lấy chi tiết tiến độ ký kết của một hợp đồng**
> ```
> GET /api/v1/contracts/{contract_id}/signing-progress
> Headers: Authorization: Bearer {token}
> Response:
> {
>   "contract_id": "393113",
>   "contract_name": "Hợp đồng lao động có thời hạn MDH",
>   "contract_code": "TxYylpiQ",
>   "overall_status": "processing",
>   "sign_deadline": "2026-09-01",
>   "participants": [
>     {
>       "name": "Nguyễn Văn A",
>       "email": "nguyenvana@mobifone.vn",
>       "phone": "0901234567",
>       "role": "reviewer",
>       "organization": "Trung tâm CNTT MobiFone",
>       "status": "completed",
>       "action_date": "2026-08-20T10:30:00",
>       "ordering": 1
>     },
>     {
>       "name": "Trần Thị B",
>       "email": "tranthib@partner.com",
>       "phone": "0912345678",
>       "role": "signer",
>       "organization": "Công ty ABC",
>       "partner_type": "supplier",
>       "status": "pending",
>       "action_date": null,
>       "ordering": 2,
>       "sign_type": "USB Token"
>     }
>   ],
>   "progress_summary": {
>     "total_participants": 4,
>     "completed": 2,
>     "pending": 1,
>     "rejected": 0,
>     "in_progress": 1
>   }
> }
> ```

> **API 2.2: Tra cứu thông tin đối tác/khách hàng/nhà cung cấp**
> ```
> GET /api/v1/partners/search
> Headers: Authorization: Bearer {token}
> Query params:
>   - keyword: string (tên, email, hoặc mã số thuế)
>   - partner_type?: string (customer/supplier/partner)
>   - org_id: string
> Response:
> {
>   "entities": [
>     {
>       "id": "partner_001",
>       "name": "Công ty TNHH ABC",
>       "tax_code": "0123456789",
>       "type": "supplier",
>       "email": "contact@abc.com",
>       "phone": "028-1234567",
>       "address": "123 Đường XYZ, Q1, TP.HCM",
>       "representative": "Nguyễn Văn A",
>       "contract_count": 5,
>       "latest_contract": {
>         "id": "393113",
>         "name": "HĐ cung cấp thiết bị CNTT",
>         "status": "completed"
>       }
>     }
>   ]
> }
> ```

> **API 2.3: Lấy lịch sử xử lý (audit trail) của hợp đồng**
> ```
> GET /api/v1/contracts/{contract_id}/history
> Headers: Authorization: Bearer {token}
> Response:
> {
>   "contract_id": "393113",
>   "events": [
>     {
>       "timestamp": "2026-08-18T09:00:00",
>       "action": "created",
>       "actor": "Nguyễn Văn A",
>       "details": "Tạo hợp đồng mới"
>     },
>     {
>       "timestamp": "2026-08-20T10:30:00",
>       "action": "reviewed",
>       "actor": "Trần Thị B",
>       "details": "Xem xét và chấp thuận"
>     }
>   ]
> }
> ```

> [!NOTE]
> API 2.1 (signing-progress) là API **quan trọng nhất** cho tính năng này. Nếu PTPM chưa có sẵn API riêng, có thể kiểm tra xem API lấy chi tiết hợp đồng hiện có (trang detail) đã trả về thông tin luồng ký chưa — nếu rồi thì phía AI có thể dùng lại API đó.

---

### 🔷 Tính năng 3: Nhận diện thông tin người ký/nhận từ file DOCX & gợi ý luồng ký

**Nghiệp vụ:** Nhận diện họ tên, vai trò, đơn vị và thông tin liên hệ của người ký/người nhận trong tài liệu; điền gợi ý vào luồng ký đối với các hợp đồng tải lên với định dạng Docx.

#### Phân tích chi tiết

Đây là tính năng **phức tạp nhất**, yêu cầu:
1. **Upload file DOCX** → AI đọc nội dung
2. **AI phân tích nội dung** bằng LLM để nhận diện:
   - Họ tên người ký (bên A, bên B)
   - Vai trò (Giám đốc, Kế toán trưởng, Đại diện pháp luật...)
   - Đơn vị/tổ chức
   - Thông tin liên hệ (email, SĐT nếu có trong hợp đồng)
3. **Trả về gợi ý luồng ký** dưới dạng cấu trúc JSON để frontend có thể tự động điền vào form

#### Mô tả API dự kiến mà phía AI cần có (yêu cầu bên PTPM)

> **API 3.1: Upload file DOCX để phân tích** *(Phía AI tự xử lý — không cần PTPM)*
> 
> Phía AI Agent đã có sẵn cơ chế upload file (`/mnt/user-data/uploads`) và đọc file (tool `read_file`). Project DeerFlow cũng hỗ trợ tự động convert DOCX → Markdown. Phần nhận diện thông tin sẽ do AI (LLM) tự phân tích.

> **API 3.2: Lấy danh sách người dùng/nhân sự trong tổ chức (để matching)**
> ```
> GET /api/v1/organizations/{org_id}/users
> Headers: Authorization: Bearer {token}
> Query params:
>   - keyword?: string (tên, email)
>   - role?: string (signer/reviewer/coordinator)
>   - page: int
>   - size: int
> Response:
> {
>   "users": [
>     {
>       "id": "user_001",
>       "name": "Nguyễn Văn A",
>       "email": "nguyenvana@mobifone.vn",
>       "phone": "0901234567",
>       "position": "Giám đốc Trung tâm",
>       "department": "Trung tâm CNTT MobiFone",
>       "org_id": "123",
>       "available_sign_types": ["USB Token", "HSM", "eKYC"]
>     }
>   ]
> }
> ```

> **API 3.3: Pre-fill / Gợi ý luồng ký cho hợp đồng**
> ```
> POST /api/v1/contracts/{contract_id}/suggest-signing-flow
> Headers: Authorization: Bearer {token}
> Body:
> {
>   "contract_id": "393113",
>   "suggested_flow": {
>     "internal_org": {
>       "reviewers": [
>         {
>           "name": "Nguyễn Văn A",
>           "email": "nguyenvana@mobifone.vn",
>           "ordering": 1
>         }
>       ],
>       "signers": [
>         {
>           "name": "Trần Văn B",
>           "email": "tranvanb@mobifone.vn",
>           "sign_type": "USB Token",
>           "ordering": 2
>         }
>       ],
>       "clerks": []
>     },
>     "partner_org": {
>       "coordinator": {
>         "name": "Lê Thị C",
>         "email": "lethic@partner.com"
>       },
>       "signers": [
>         {
>           "name": "Phạm Văn D",
>           "email": "phamvand@partner.com",
>           "sign_type": "eKYC",
>           "ordering": 1
>         }
>       ]
>     },
>     "partner_individual": {
>       "signers": []
>     }
>   }
> }
> Response:
> {
>   "status": "accepted",
>   "prefill_url": "https://econtractdev.mobifone.ai/main/form-contract/create?prefill=abc123"
> }
> ```

> [!IMPORTANT]
> **Phương án thay thế nếu PTPM chưa có API 3.3:** Phía AI có thể chỉ trả kết quả phân tích qua chat (dạng bảng Markdown), người dùng tự copy thông tin. Hoặc frontend eContract Agentic hiển thị form tương tác để người dùng xác nhận gợi ý rồi redirect sang eContract chính.

> [!WARNING]
> **API 3.2 (danh sách users) rất quan trọng** để AI có thể matching tên nhận diện được từ DOCX với user thực tế trong hệ thống. Nếu không có API này, AI chỉ có thể trả raw text nhận diện mà không biết email/role chính xác.

---

## Tổng hợp: Nội dung điền cột "Mô tả API dự kiến mà phía AI cần có"

### Hàng 1: Email Draft

```
Phía AI cần các API sau từ hệ thống eContract:

1. GET /api/v1/email-templates — Lấy danh sách mẫu email (template) có trong hệ thống.
   Đầu vào: token xác thực, org_id, loại mẫu (tùy chọn).
   Đầu ra: Danh sách template kèm subject_template, body_template, available_variables.

2. GET /api/v1/email-templates/{template_id} — Lấy chi tiết 1 mẫu email.
   Đầu ra: Nội dung mẫu + danh sách biến có thể thay thế + dữ liệu mẫu.

3. POST /api/v1/email-drafts — Lưu bản nháp email (tùy chọn, nếu muốn lưu trực tiếp trên hệ thống).
   Đầu vào: template_id, contract_id, subject, body, recipients, cc.
   Đầu ra: draft_id, preview_url.

Đầu ra phía AI: Nội dung email hoàn chỉnh (subject + body) dựa trên mẫu + ngữ cảnh hợp đồng. 
Không tự động gửi; chỉ trả bản nháp cho người dùng xem trước.

Phương án thay thế: Nếu chưa có API, PTPM cung cấp danh sách mẫu email dạng file tĩnh 
(JSON/Excel), phía AI sẽ hardcode mẫu và generate nội dung qua chat.
```

### Hàng 2: Tra cứu trạng thái & tiến độ

```
Phía AI cần các API bổ sung từ hệ thống eContract (ngoài API search đã có ở Phase 1):

1. GET /api/v1/contracts/{contract_id}/signing-progress — Lấy chi tiết tiến độ ký kết.
   Đầu vào: token xác thực, contract_id.
   Đầu ra: Danh sách participants (tên, email, vai trò, tổ chức, trạng thái ký, 
   ngày ký, thứ tự), tóm tắt tiến độ (tổng/đã ký/chờ ký/từ chối).

2. GET /api/v1/partners/search — Tra cứu thông tin đối tác/khách hàng/nhà cung cấp.
   Đầu vào: token xác thực, keyword (tên/email/MST), partner_type, org_id.
   Đầu ra: Thông tin đối tác (tên, MST, loại, liên hệ, địa chỉ, người đại diện, 
   số lượng HĐ, HĐ gần nhất).

3. GET /api/v1/contracts/{contract_id}/history — Lấy lịch sử xử lý hợp đồng.
   Đầu vào: token xác thực, contract_id.
   Đầu ra: Danh sách sự kiện (thời gian, hành động, người thực hiện, chi tiết).

Lưu ý: API cần phân quyền theo token người dùng, chỉ trả dữ liệu thuộc phạm vi 
quyền truy cập. Đây là cách đang hoạt động ở Phase 1.

Đầu ra phía AI: Bản tóm tắt tiến độ ký, thông tin đối tác, lịch sử hợp đồng 
dưới dạng ngôn ngữ tự nhiên + bảng biểu, kèm link trực tiếp đến hợp đồng.
```

### Hàng 3: Nhận diện người ký từ DOCX & gợi ý luồng ký

```
Phía AI cần các API sau từ hệ thống eContract:

1. GET /api/v1/organizations/{org_id}/users — Lấy danh sách nhân sự trong tổ chức.
   Đầu vào: token xác thực, org_id, keyword (tùy chọn), role (tùy chọn).
   Đầu ra: Danh sách users (tên, email, SĐT, chức vụ, phòng ban, loại ký khả dụng).
   Mục đích: Matching tên nhận diện từ DOCX với user thực tế trong hệ thống.

2. POST /api/v1/contracts/{contract_id}/suggest-signing-flow — Gửi gợi ý luồng ký.
   Đầu vào: contract_id, cấu trúc luồng ký gợi ý (reviewers, signers, clerks cho 
   từng bên: tổ chức nội bộ, đối tác tổ chức, đối tác cá nhân), bao gồm tên, 
   email, loại ký, thứ tự.
   Đầu ra: Xác nhận + URL pre-fill để người dùng chỉnh sửa trên giao diện eContract.

Quy trình xử lý phía AI:
- Người dùng upload file DOCX → Hệ thống AI convert sang text/Markdown
- LLM phân tích nội dung, nhận diện: họ tên, vai trò, đơn vị, thông tin liên hệ 
  của các bên ký kết
- AI gọi API danh sách users để matching và xác thực thông tin
- AI trả kết quả gợi ý luồng ký cho người dùng xem trước và xác nhận

Phương án thay thế: Nếu chưa có API suggest-signing-flow, phía AI trả kết quả 
phân tích dạng bảng qua chat (họ tên, vai trò, đơn vị, gợi ý vị trí trong luồng ký).
Người dùng tự điền vào form tạo hợp đồng.
```

---

## Phía AI cần làm gì (phác thảo công việc trong project)

### Tính năng 1: Email Draft

| # | Việc cần làm | Vị trí trong project |
|---|---|---|
| 1 | Tạo tool `get_email_templates` | `backend/packages/harness/deerflow/tools/builtins/email_draft_tool.py` |
| 2 | Tạo tool `generate_email_draft` (dùng LLM để sinh email dựa trên template + context) | Cùng file trên |
| 3 | Tạo tool `save_email_draft` (gọi API PTPM nếu có) | Cùng file trên |
| 4 | Tạo Skill `email-draft-assistance` | `skills/public/email-draft-assistance/SKILL.md` |
| 5 | Đăng ký tools vào `__init__.py` và `tools.py` | `backend/packages/harness/deerflow/tools/builtins/__init__.py`, `tools.py` |

### Tính năng 2: Tra cứu tiến độ ký kết

| # | Việc cần làm | Vị trí trong project |
|---|---|---|
| 1 | Tạo tool `get_signing_progress` | `backend/packages/harness/deerflow/tools/builtins/signing_progress_tool.py` |
| 2 | Tạo tool `search_partners` | `backend/packages/harness/deerflow/tools/builtins/partner_search_tool.py` |
| 3 | Tạo tool `get_contract_history` | `backend/packages/harness/deerflow/tools/builtins/contract_history_tool.py` |
| 4 | Cập nhật Skill `search-contract-information` để bao gồm luồng tra cứu tiến độ | `skills/public/search-contract-information/SKILL.md` |
| 5 | Đăng ký tools mới | `__init__.py`, `tools.py` |

### Tính năng 3: Nhận diện DOCX & gợi ý luồng ký

| # | Việc cần làm | Vị trí trong project |
|---|---|---|
| 1 | Tạo tool `extract_signer_info_from_docx` (đọc DOCX, dùng LLM phân tích) | `backend/packages/harness/deerflow/tools/builtins/docx_signer_extraction_tool.py` |
| 2 | Tạo tool `match_users_in_org` (gọi API danh sách users, matching) | Cùng file hoặc file riêng |
| 3 | Tạo tool `suggest_signing_flow` (tổng hợp kết quả + gọi API gợi ý nếu có) | `backend/packages/harness/deerflow/tools/builtins/signing_flow_suggestion_tool.py` |
| 4 | Tạo Skill `docx-signer-recognition` | `skills/public/docx-signer-recognition/SKILL.md` |
| 5 | Đăng ký tools mới | `__init__.py`, `tools.py` |
| 6 | Thêm dependency `python-docx` vào `pyproject.toml` (nếu cần đọc DOCX ngoài cơ chế convert sẵn) | `backend/pyproject.toml` |

---

## Open Questions (cần xác nhận với bên PTPM)

> [!IMPORTANT]
> **Câu hỏi quan trọng nhất cần gửi cho PTPM:**

1. **Email templates:** Hệ thống eContract hiện tại đã có API lấy danh sách mẫu email chưa? Hay mẫu email được quản lý cố định trong code frontend? → Quyết định phía AI hardcode mẫu hay gọi API động.

2. **Chi tiết hợp đồng:** API hiện tại (trang chi tiết hợp đồng) đã trả về thông tin luồng ký (danh sách participants + trạng thái từng người) chưa? Nếu rồi → phía AI có thể dùng lại, chỉ cần biết endpoint + format response. Nếu chưa → cần PTPM bổ sung.

3. **Danh sách users/nhân sự:** Có API nào hiện tại cho phép tra cứu danh sách nhân sự theo tổ chức không? → Rất quan trọng cho tính năng 3.

4. **Pre-fill form:** PTPM có hỗ trợ cơ chế pre-fill form tạo hợp đồng qua URL params hoặc API không? → Quyết định tính năng gợi ý luồng ký chỉ hiển thị dạng text hay có thể tự động điền.

5. **Upload DOCX:** Khi người dùng upload DOCX tạo hợp đồng trên eContract, file đó có thể truy cập từ API không (ví dụ: GET file content)? Hay phía AI chỉ nhận file khi người dùng upload trực tiếp qua giao diện chat?

6. **Thông tin đối tác/nhà cung cấp:** Hệ thống eContract có quản lý danh bạ đối tác/nhà cung cấp/khách hàng không? Nếu có → cần API tra cứu.

---

## Phân bổ trách nhiệm

| Bên | Trách nhiệm |
|---|---|
| **PTPM (eContract)** | Cung cấp/phát triển các API REST như mô tả ở trên. Đảm bảo phân quyền theo token user. Cung cấp tài liệu API (Swagger/OpenAPI). |
| **Phía AI (eContract Agentic)** | Phát triển tools mới gọi API từ PTPM. Tạo Skills hướng dẫn Agent. Viết prompt để LLM nhận diện thông tin từ DOCX. Tích hợp vào gateway chat streaming. |
| **Chung** | Thống nhất format request/response. Test end-to-end trên môi trường dev. |

---

## Verification Plan

### Automated Tests
- Unit test cho từng tool mới (mock API response)
- Integration test gọi `/api/chat/stream` với các prompt mẫu cho 3 tính năng

### Manual Verification
- Test trên server deploy (Ubuntu) với token eContract thật
- Kiểm tra phân quyền: user khác tổ chức không thể truy cập data
- Upload DOCX mẫu → kiểm tra kết quả nhận diện
