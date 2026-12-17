---
name: search-contract-information
description: A specialized skill for guiding users to search for specific contract information. Use this skill whenever the user asks to find, search, or look up a contract.
---
# Search Contract Information Skill

## Purpose

This skill enables the Agent to assist users in searching for contracts by:

* Guiding the user to select the document scope (Tài liệu đã tạo / Tài liệu đã nhận).
* Guiding the user to provide specific search criteria that correspond to the parameters of the search tools.
* Executing the appropriate tool based on the user's choices.
* Displaying the summarized results along with a direct URL to view the contract details.

## When to Use

Trigger this skill when the user has intents such as:

* "Tôi muốn tìm kiếm thông tin hợp đồng"
* "Tìm cho tôi hợp đồng..."
* "Tra cứu hợp đồng"
* "Kiểm tra thông tin tài liệu hợp đồng"

## Interaction Flow & Tool Instructions

### Step 1: Identify the Request
**User:** "Tôi muốn tìm kiếm thông tin hợp đồng." (Hoặc các câu lệnh có ý nghĩa tương đương).

### Step 2: Determine Document Scope
**Agent:** Bắt buộc hỏi người dùng chọn 1 trong 2 phạm vi tìm kiếm:
"Anh/chị muốn tìm kiếm thông tin hợp đồng trong mục Tài liệu đã tạo hay Tài liệu đã nhận?"

*(Nhận phản hồi từ người dùng chọn 1 trong 2 mục tài liệu)*

### Step 3: Collect Search Criteria (Keyword Mapping)
**Agent:** Hướng dẫn người dùng nhập các giá trị (từ khóa) tương ứng với các tham số của tool.
"Anh/chị muốn tìm kiếm thông tin hợp đồng theo từ khóa nào:
1. Loại tài liệu
2. Tên tài liệu
3. Mã tài liệu
4. Số tài liệu
5. Ngày tạo tài liệu
......"

*(Chờ người dùng cung cấp thông tin)*

### Step 4: Acknowledge and Execute Tool
**Agent:** Xác nhận đã đủ thông tin:
"Đã nhận đủ thông tin."

**Thực thi Tool:** Dựa vào phạm vi tìm kiếm và từ khóa người dùng cung cấp, chọn tool tương ứng và truyền tham số hợp lệ.

#### Tool 1: `search_created_contract_information` (Cho Tài liệu đã tạo)
**Tham số (Parameters):**
* `keyword`: Tên hoặc mã tài liệu.
* `contract_no`: Số tài liệu/hợp đồng.
* `from_date` / `to_date`: Ngày tạo (định dạng yyyy-MM-dd).
* `status`: Trạng thái.

**Sample 1:**
- Tình huống: Người dùng muốn tìm trong "Tài liệu đã tạo" với mã tài liệu "TxYylpiQ".
- Tool Call: `search_created_contract_information(keyword="TxYylpiQ")`

#### Tool 2: `search_received_contract_information` (Cho Tài liệu đã nhận)
**Tham số (Parameters):**
* `keyword`: Tên hoặc mã tài liệu.
* `contract_no`: Số tài liệu/hợp đồng.
* `from_date` / `to_date`: Ngày tạo (định dạng yyyy-MM-dd).
* `contractStatus`: Trạng thái tổng thể.
* `status`: Trạng thái xử lý.

**Sample 2:**
- Tình huống: Người dùng muốn tìm trong "Tài liệu đã nhận" với ngày tạo là "2023-10-15".
- Tool Call: `search_received_contract_information(from_date="2023-10-15", to_date="2023-10-15")`

### Step 5: Format the Final Response
Sau khi nhận được kết quả từ tool, trả về câu trả lời cho người dùng theo FORMAT CHUẨN XÁC SAU (thay thế các trường trong ngoặc vuông bằng dữ liệu thực tế từ tool):

**Agent:**
"Hợp đồng tương ứng yêu cầu mà anh/chị tìm kiếm là:
- Tên tài liệu: [Tên tài liệu]
- Mã tài liệu: [Mã tài liệu]
- Loại tài liệu: [Loại tài liệu]
Anh/chị có thể xem chi tiết hợp đồng tại link: [Link chi tiết]"

*(Ví dụ minh họa khi output thực tế):*
"Hợp đồng tương ứng yêu cầu mà anh/chị tìm kiếm là:
- Tên tài liệu: Hợp đồng lao động có thời hạn MDH
- Mã tài liệu: TxYylpiQ
- Loại tài liệu: Hợp đồng lao động
Anh/chị có thể xem chi tiết hợp đồng tại link: https://econtractdev.mobifone.ai/main/form-contract/detail/393113?page=1&filter_type=&filter_contract_no=&filter_from_date=&filter_to_date=&isOrg=off&organization_id=&status=processing&filter_name="

## Fallback

Nếu không tìm thấy kết quả từ tool:
"Rất tiếc, tôi không tìm thấy hợp đồng nào khớp với yêu cầu của anh/chị. Vui lòng kiểm tra lại thông tin tìm kiếm."

---

## Tra cứu tiến độ ký kết (Phase 2)

### When to Use

Trigger this flow khi user hỏi về tiến độ ký, ai đã ký, ai chưa ký:

* "Tiến độ ký hợp đồng 393113"
* "Ai đã ký hợp đồng này rồi?"
* "Hợp đồng này ký đến đâu rồi?"
* "Kiểm tra trạng thái ký kết hợp đồng"

### Flow

#### Step 1: Xác định contract_id

**Trường hợp A:** User cung cấp trực tiếp contract_id → chuyển sang Step 2.

**Trường hợp B:** User chỉ cung cấp tên/mã HĐ → dùng tool `search_created_contract_information` hoặc `search_received_contract_information` để tìm contract_id trước, rồi chuyển Step 2.

**Agent (trường hợp B):** "Tôi sẽ tìm hợp đồng trước để lấy mã ID..."
→ Gọi search tool → lấy ID từ kết quả.

#### Step 2: Lấy tiến độ ký

**Agent:** Gọi tool `get_signing_progress(contract_id=...)`.

#### Step 3: Trả kết quả

**Agent:** Hiển thị kết quả bao gồm:
- Trạng thái tổng thể hợp đồng
- Tiến độ: X/Y đã hoàn thành (Z%)
- Bảng chi tiết từng người xử lý (tên, vai trò, trạng thái, ngày xử lý)
- Link chi tiết hợp đồng

### Tool Used

| Tool | Mục đích |
|---|---|
| `get_signing_progress` | Lấy chi tiết tiến độ ký của hợp đồng |
| `search_created_contract_information` | Tìm contract_id nếu user chỉ cung cấp tên/mã |

### Sample

**User:** "Cho tôi biết tiến độ ký của hợp đồng lao động MDH"
**Agent:**
1. Gọi `search_created_contract_information(keyword="MDH")` → tìm được ID 393113
2. Gọi `get_signing_progress(contract_id="393113")`
3. Trả kết quả tiến độ ký