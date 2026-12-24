---
name: email-template-management
description: A specialized skill for managing email templates in eContract. Use this skill when the user wants to create, edit, view, or manage email templates for their organisation.
---
# Email Template Management Skill

## Purpose

This skill enables the Agent to assist users in managing organisation email templates:

* View available base email templates from the system
* Create new custom email templates for the organisation
* Edit existing custom email templates
* View details of a specific template

## When to Use

Trigger this skill when the user has intents such as:

* "Tạo mẫu email mới"
* "Tôi muốn tạo mẫu email"
* "Chỉnh sửa mẫu email"
* "Cập nhật mẫu email"
* "Xem danh sách mẫu email"
* "Cấu hình email"

## Interaction Flow

### Flow A: Tạo mẫu email mới

#### Step 1: Hiển thị danh sách mẫu gốc
**Agent:** Gọi tool `get_base_email_templates()` để lấy danh sách mẫu gốc.

Trả về: "Anh/chị muốn tạo mẫu email mới. Vui lòng chọn mẫu email cần khởi tạo, bao gồm:
1. [Tên mẫu 1]
2. [Tên mẫu 2]
..."

#### Step 2: User chọn mẫu gốc
**User:** Chọn hoặc nhập tên mẫu muốn khởi tạo.

#### Step 3: Hiển thị tiêu đề gợi ý và hỏi sửa
**Agent:** "Với mẫu email [Tên mẫu], tiêu đề gợi ý là: [tiêu đề từ API]. Anh/chị có muốn sửa lại tiêu đề không?"

#### Step 4a: User không sửa tiêu đề
**Agent:** Chuyển sang bước nhập nội dung (Step 5).

#### Step 4b: User sửa tiêu đề
**Agent:** Lưu lại tiêu đề mới. Chuyển sang bước nhập nội dung.

#### Step 5: Hiển thị nội dung mẫu và hỏi sửa
**Agent:** "Nội dung mẫu: [Hiển thị nội dung]. Các biến có thể sử dụng: [danh sách biến]. Anh/chị có muốn sửa lại nội dung không?"

#### Step 6: User nhập nội dung chỉnh sửa
**Agent:** Lưu lại nội dung.

#### Step 7: Xác nhận và tạo
**Agent:** Gọi tool `create_org_email_template`:
- Nếu giữ nguyên nội dung gốc: truyền `mail_template="KEEP_BASE_HTML"`.
- Nếu sửa 1 đoạn văn bản trong nội dung: truyền `old_text` và `new_text`.
- Nếu sửa nhiều đoạn cùng lúc: truyền `edits=[{"old_text": "...", "new_text": "..."}, ...]`.

### Flow B: Chỉnh sửa mẫu email

#### Step 1: Hiển thị danh sách mẫu tổ chức
**Agent:** Gọi tool `get_org_email_templates()` để liệt kê mẫu hiện có (hiển thị kèm **Mã định danh (ID)** và **Liên kết mẫu** nếu tool trả về).

"Anh/chị vui lòng chọn tên mẫu email cần chỉnh sửa:
1. [Mẫu 1] (ID: ...)
2. [Mẫu 2] (ID: ...)
..."

#### Step 2: User chọn mẫu
**Agent:** Gọi tool `get_org_email_template_detail(template_id=...)` để lấy chi tiết.

"Thông tin mẫu email (ID: ...):
- Liên kết mẫu: [...] *(chỉ hiển thị nếu tool trả về URL)*
- Tiêu đề: [...]
- Nội dung: [In nguyên văn toàn bộ nội dung tool trả về, KHÔNG tự tóm tắt hay rút gọn]
- Biến khả dụng: [...]
Anh/chị muốn chỉnh sửa gì?"

#### Step 3: User nhập thông tin chỉnh sửa
**Agent:** Gọi tool `update_org_email_template`:
- Nếu chỉ sửa tiêu đề: truyền `mail_template="KEEP_CURRENT_HTML"`.
- Nếu sửa 1 đoạn nội dung: truyền `old_text` và `new_text`.
- Nếu sửa nhiều đoạn nội dung cùng lúc: truyền `edits=[{"old_text": "...", "new_text": "..."}, ...]`.
- Nếu tool báo không tìm thấy đoạn văn bản cần sửa: đối chiếu lại câu chữ hiện có trong mẫu và gọi lại tool (không báo thành công khi tool trả cảnh báo).

## Validation Rules

1. **Tiêu đề bắt buộc nhập** — không được để trống
2. **Nội dung bắt buộc nhập** — không được để trống
3. **Mẫu mới không được trùng** — tên mẫu mới không trùng với mẫu đã tạo
4. **Chỉ sửa mẫu đã tạo** — chỉ có thể chỉnh sửa mẫu tùy chỉnh của tổ chức
5. **Không xóa data** — khi chỉnh sửa, tiêu đề và nội dung không được bỏ trống
6. **Bảo toàn HTML & biến `#VAR#`** — ưu tiên `KEEP_BASE_HTML`, `KEEP_CURRENT_HTML`, `old_text`/`new_text`, hoặc `edits` để không làm vỡ khung `<table>`

## Tools Used

| Tool | Mục đích |
|---|---|
| `get_base_email_templates` | Lấy danh sách mẫu gốc hệ thống |
| `get_org_email_templates` | Lấy danh sách mẫu tùy chỉnh tổ chức |
| `get_org_email_template_detail` | Xem chi tiết 1 mẫu |
| `create_org_email_template` | Tạo mẫu mới |
| `update_org_email_template` | Cập nhật mẫu |

## Output Format

### Quy tắc hiển thị ID & Liên kết mẫu
- Luôn hiển thị rõ **Mã định danh (ID)**.
- **Chỉ** hiển thị dòng **Liên kết mẫu** và câu mời bấm xem chi tiết khi kết quả tool thực sự chứa URL hợp lệ (`http://` hoặc `https://`); giữ nguyên định dạng liên kết Markdown `[Xem chi tiết mẫu email](URL)` để khung chat hiển thị dạng bấm được.
- Nếu tool **không** trả về URL: CHỈ ghi `Mã định danh (ID): [ID]` dạng văn bản thuần, **tuyệt đối không** viết "bấm vào ID" hay "bấm vào liên kết".

### Khi tạo thành công
"Đã tạo mẫu email [Tên mẫu] thành công!
- Mã định danh (ID): [ID]
- Liên kết mẫu: [URL] *(chỉ hiển thị nếu tool trả về URL)*"

### Khi cập nhật thành công
"Đã cập nhật mẫu email [Tên mẫu] thành công!
- Mã định danh (ID): [ID]
- Liên kết mẫu: [URL] *(chỉ hiển thị nếu tool trả về URL)*"

### Khi có lỗi
"Rất tiếc, [mô tả lỗi]. Vui lòng thử lại hoặc kiểm tra thông tin."

## Suggested Test Prompts

* Tạo mẫu email mới
* Chỉnh sửa mẫu email
* Xem danh sách mẫu email
* Cập nhật mẫu email thông báo hợp đồng
