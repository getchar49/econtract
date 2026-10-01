# Hệ thống Hỗ trợ Hợp đồng Điện tử Thông minh (eContract Agentic System)

Tài liệu này hướng dẫn chi tiết về triển khai DeerFlow chuyên dụng cho nghiệp vụ hợp đồng điện tử (eContract), bao gồm các tính năng mới, công cụ tích hợp và hướng dẫn sử dụng API Streaming.

## 1. Tổng quan hệ thống

eContract Agentic là một phiên bản tùy chỉnh của nền tảng DeerFlow, được tối ưu hóa để hỗ trợ người dùng tương tác và quản lý hợp đồng điện tử. Hệ thống kết hợp sức mạnh của LLM (Large Language Models) với các công cụ nghiệp vụ thực tế để cung cấp các luồng hướng dẫn, tra cứu thông tin và tạo báo cáo hợp đồng.

### Các tính năng chính (Skills):
- **Hướng dẫn tạo hợp đồng (Contract Creation Guidance):** Tư vấn và hướng dẫn chi tiết các bước tạo tài liệu hợp đồng (Tài liệu đơn lẻ không theo mẫu, Tài liệu đơn lẻ theo mẫu, Tài liệu theo lô).
- **Tìm kiếm thông tin hợp đồng (Search Contract Information):** Cho phép người dùng tìm kiếm hợp đồng trong phạm vi "Tài liệu đã tạo" hoặc "Tài liệu đã nhận" dựa trên tiêu chí như loại tài liệu, mã/số tài liệu, ngày tạo và trạng thái.
- **Báo cáo trạng thái hợp đồng (Contract Status Report):** Thống kê số lượng hợp đồng theo các trạng thái khác nhau (Hoàn thành, Đang xử lý, Từ chối, Hủy bỏ...) với bộ lọc theo tổ chức và khoảng thời gian (Từ ngày - Đến ngày).

---

## 2. Công cụ tích hợp (Tools)

Hệ thống đã tích hợp các công cụ backend xử lý trực tiếp nghiệp vụ cho eContract:

- **`search_created_contract_information` & `search_received_contract_information`**:
  - **Chức năng:** Truy vấn danh sách tài liệu hợp đồng đã tạo hoặc đã nhận từ hệ thống eContract.
  - **Dữ liệu trả về:** Danh sách hợp đồng khớp yêu cầu kèm thông tin tóm tắt (tên, mã, loại) và đường dẫn URL trực tiếp để xem chi tiết.
- **`contract_status_report`**:
  - **Chức năng:** Lấy dữ liệu báo cáo thống kê số lượng hợp đồng theo trạng thái.
  - **Dữ liệu trả về:** Bảng thống kê chi tiết trạng thái hợp đồng, tự động phân quyền theo tổ chức của người dùng.
- **Tập lệnh hướng dẫn (`get_guidance.py`)**: Cung cấp nội dung hướng dẫn từng bước dựa vào loại hợp đồng do người dùng lựa chọn.

---

## 3. Hướng dẫn sử dụng API Streaming (`/stream`)

Đây là phương thức tương tác chính giữa Frontend/Client và Backend Agent để đạt được trải nghiệm phản hồi thời gian thực (real-time).

> [!IMPORTANT]
> Xem tài liệu hướng dẫn chi tiết và các ví dụ tích hợp đầy đủ tại: [**Tài liệu Hướng dẫn API Streaming (Google Docs)**](https://docs.google.com/document/d/17BtvNsnci3Jsix6w_-YC5D3IsOg-x8W9QQRIQjJ69BY/edit?usp=sharing)


### Endpoint
`POST /api/chat/stream`

### Request Header
```http
Content-Type: application/json
Authorization: Bearer <your_api_key> (nếu có)
```

### Request Body (JSON)
| Trường | Kiểu dữ liệu | Mô tả |
| :--- | :--- | :--- |
| `message` | string | **Bắt buộc.** Nội dung tin nhắn của người dùng. |
| `bot_id` | string | **Bắt buộc.** Định danh của Bot (ví dụ: `invoice_assistant`). |
| `thread_id` | string | **Bắt buộc.** ID phiên hội thoại (để duy trì ngữ cảnh). |
| `message_id` | string | ID định danh tin nhắn (được dùng làm `request_id` trong luồng SSE). |
| `answer_id` | string | ID định danh câu trả lời (tùy chọn). |
| `org_id` | string | ID của tổ chức (dùng để xác định quyền truy cập dữ liệu hợp đồng). |
| `token_authorization` | string | Token API xác thực của người dùng. |
| `thinking_enabled` | boolean | Bật chế độ suy nghĩ mở rộng của model (mặc định: `true`). |
| `plan_mode` | boolean | Bật chế độ lập kế hoạch / Todo List (mặc định: `false`). |
| `subagent_enabled` | boolean | Cho phép ủy quyền cho các sub-agent (mặc định: `false`). |
| `web_search_enabled`| boolean | Cho phép Bot tìm kiếm thông tin trên Web (mặc định: `false`). |
| `recursion_limit` | integer | Giới hạn số bước lặp tối đa của Agent (mặc định: `100`, tối đa `500`). |
| `agent_name` | string | Tên của Agent cụ thể muốn sử dụng (nếu có nhiều agent). |

### SSE Events (Server-Sent Events)
Hệ thống trả về luồng dữ liệu với các loại sự kiện sau:

1.  **`event: message`**: Trả về các đoạn nội dung tin nhắn của AI hoặc kết quả từ công cụ.
    - AI Delta: `{"type": "ai", "content": "Dạ, em đang...", "id": "..."}`
    - Tool Result: `{"type": "tool", "content": "...", "name": "search_created_contract_information"}`
2.  **`event: tool_call`**: Thông báo Agent đang gọi một công cụ cụ thể.
    - Dữ liệu: `{"tool_calls": [{"name": "search_created_contract_information", "args": {...}}]}`
3.  **`event: values`**: Trả về trạng thái cuối cùng của phiên (Tiêu đề hội thoại, Artifacts).
4.  **`event: end`**: Kết thúc luồng streaming.
    - Dữ liệu: `{"usage": {"total_tokens": 123}, "request_id": "..."}`
5.  **`event: error`**: Thông báo lỗi trong quá trình xử lý.

### Ví dụ gọi API (Python)
```python
import requests
import json

url = "http://localhost:2027/api/chat/stream"
payload = {
    "message": "Tạo báo cáo thống kê hợp đồng từ 01/04/2026 đến 30/04/2026",
    "bot_id": "econtract_agent",
    "thread_id": "session_001",
    "org_id": "123",
    "token_authorization": "ey..."
}

response = requests.post(url, json=payload, stream=True)

for line in response.iter_lines():
    if line:
        decoded_line = line.decode('utf-8')
        if decoded_line.startswith("data: "):
            data = json.loads(decoded_line[6:])
            print(data.get("content", ""), end="", flush=True)
```

---

## 4. Cấu hình và Triển khai



### 4.1. Cấu hình biến môi trường (`.env`)

Tạo file `.env` trong thư mục `backend/` để thiết lập các kết nối cơ sở dữ liệu, quan sát (observability) và các dịch vụ bổ trợ.

```bash
# Langfuse (Quan sát và đánh giá LLM)
LANGFUSE_HOST=http://[IP_ADDRESS]
LANGFUSE_PUBLIC_KEY=pk-lf-1234
LANGFUSE_SECRET_KEY=sk-lf-1234

# Cấu hình RAG (Dữ liệu tri thức)
ASYNC_POSTGRES_URI=postgresql+psycopg://postgres_user:postgres_password@[IP_ADDRESS]/public_docs_db
ASYNC_MARIA_URI=mysql+asyncmy://rag_user:user_password_123@[IP_ADDRESS]/secure_docs_db?charset=utf8mb4
WEAVIATE_HOST=[IP_ADDRESS]
WEAVIATE_PORT=8004
WEAVIATE_GRPC_PORT=8005

# Cấu hình Image Generation
URL_GEN_IMAGE=http://[IP_ADDRESS]/generate-image

# Các Key bảo mật khác
GATEWAY_API_KEY=your_secure_gateway_key
DEERFLOW_API_KEY=your_deerflow_key
```
> **Lưu ý:** Thay thế `[IP_ADDRESS]` bằng địa chỉ IP thực tế của máy chủ triển khai.

### 4.2. Cấu hình hệ thống (`config.yaml`)

Sao chép file cấu hình mẫu và tùy chỉnh các thông số về Model và Checkpointer:

```bash
cp config.yaml.local config.yaml
```

**Các lưu ý quan trọng khi cấu hình:**

1.  **Model Selection:** Trong danh sách `models`, hệ thống sẽ sử dụng model **đầu tiên** không bị comment. Đảm bảo bạn chỉ bật đúng model mong muốn sử dụng.
2.  **Checkpointer:** Để duy trì trạng thái hội thoại giữa các lần khởi động, hãy cấu hình `checkpointer` sang PostgreSQL (như trong ví dụ dưới).

Ví dụ cấu hình Model trong `config.yaml`:
```yaml
models:
  - name: gpt-4o
    display_name: GPT-4o (Production)
    use: langchain_openai:ChatOpenAI
    model: gpt-4o
    api_key: $OPENAI_API_KEY
    supports_vision: true

checkpointer:
  type: postgres
  connection_string: postgresql://postgres_user:postgres_password@[IP_ADDRESS]:8002/econtract_agent
```

3.  **Cấu hình Tiện ích (Extensions):** Sao chép tệp cấu hình mẫu cho các phần mở rộng:
    ```bash
    cp example_extensions_config.json extensions_config.json
    ```

### 4.3. Triển khai bằng Docker

Hệ thống hỗ trợ xây dựng (build) các Docker image trực tiếp từ mã nguồn cục bộ để khởi chạy thay vì sử dụng các image dựng sẵn (pre-built).

#### A. Triển khai riêng lẻ dịch vụ Gateway (API Gateway):
Sử dụng cấu hình build trực tiếp từ Dockerfile của backend:
```bash
docker compose -f docker/docker-compose-gateway.yaml up --build -d
```

#### B. Triển khai toàn bộ hệ thống (Frontend, Gateway, LangGraph, Nginx):
Xây dựng và khởi chạy tất cả các dịch vụ từ mã nguồn gốc:
```bash
docker compose -f docker/docker-compose.yaml up --build -d
```
Hoặc có thể sử dụng lệnh Makefile đã được định nghĩa sẵn:
```bash
make up
```

> [!NOTE]
> **Cấu hình Proxy khi triển khai trên Server:**
> Nếu chạy trên máy chủ (Server) thuộc môi trường mạng nội bộ yêu cầu đi qua HTTP Proxy để kết nối internet hoặc gọi API ngoài, hãy mở bình luận (uncomment) các dòng cấu hình Proxy trong mục `environment` của tệp `docker/docker-compose-gateway.yaml`:
> ```yaml
>       - http_proxy=http://10.39.152.30:3128
>       - https_proxy=http://10.39.152.30:3128
>       - no_proxy=localhost,127.0.0.1,localaddress,.localdomain.com,172.21.0.1,172.20.0.1,172.18.0.1,172.19.0.1,172.17.0.1,10.0.0.0/24,10.0.0.0/28,10.96.0.0/12,gitlab.mobifone.vn,10.2.128.4,auth-sso.mobifone.vn,10.0.128.19
>       - HTTP_PROXY=http://10.39.152.30:3128
>       - HTTPS_PROXY=http://10.39.152.30:3128
>       - NO_PROXY=localhost,127.0.0.1,localaddress,.localdomain.com,172.21.0.1,172.20.0.1,172.18.0.1,172.19.0.1,172.17.0.1,10.0.0.0/24,10.0.0.0/28,10.96.0.0/12,gitlab.mobifone.vn,10.2.128.4,auth-sso.mobifone.vn,10.0.128.19
> ```
> Khi chạy ở môi trường phát triển cục bộ (Local Dev), hãy đảm bảo các dòng này được comment lại (`#`) để tránh làm lỗi định hướng mạng.

**Kiểm tra trạng thái hoạt động:**
```bash
docker ps
```

---

## 5. Hướng dẫn Phát triển & Khởi chạy nhanh

### 5.1. Cấu hình Frontend
Tạo tệp `.env` trong thư mục `frontend/` để kết nối với API Backend:

```env
NEXT_PUBLIC_BACKEND_BASE_URL="http://localhost:8001"
```


### 5.2. Khởi chạy toàn bộ hệ thống
Sử dụng script để khởi động đồng thời Backend, Frontend và Nginx:
```bash
bash scripts/serve.sh
```

Hệ thống sẽ khả dụng tại:
- **Ứng dụng:** `http://localhost:2027`
- **API Gateway:** `http://localhost:2027/api/*`

---
*Tài liệu này được cập nhật dựa trên các thay đổi mã nguồn mới nhất vào ngày 08/05/2026.*
