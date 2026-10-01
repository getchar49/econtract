# Hướng dẫn sử dụng API Chat Streaming

API hỗ trợ giao tiếp realtime với hệ thống thông qua cơ chế SSE (Server-Sent Events).

## Endpoint

```http id="ax2j4n"
POST /api/chat/stream
```

---

# Request Header

```http id="d7i3uv"
accept: */*
Content-Type: application/json
```

---

# Request Body

## Các trường bắt buộc

| Trường                | Kiểu dữ liệu | Mô tả                                                                                                                           |
| --------------------- | ------------ | ------------------------------------------------------------------------------------------------------------------------------- |
| `message`             | string       | Nội dung yêu cầu gửi tới hệ thống                                                                                               |
| `bot_id`              | string       | Định danh người dùng sử dụng hệ thống. Giá trị này phải là duy nhất cho từng user và không được trùng lặp giữa nhiều người dùng |
| `thread_id`           | string       | ID hội thoại để duy trì context                                                                                                 |
| `mst`                 | string       | Mã số thuế doanh nghiệp                                                                                                         |
| `unit_invoices`       | string       | Mã đơn vị hóa đơn                                                                                                               |
| `token_authorization` | string       | Token xác thực hệ thống hóa đơn                                                                                                 |
| `agent_name`          | null         | Luôn truyền giá trị `null`                                                                                                      |

---

## Các trường tùy chọn

| Trường               | Kiểu dữ liệu | Mặc định | Mô tả                   |
| -------------------- | ------------ | -------- | ----------------------- |
| `message_id`         | string       | null     | ID request              |
| `answer_id`          | string       | null     | ID câu trả lời          |
| `thinking_enabled`   | boolean      | true     | Bật chế độ suy luận     |
| `plan_mode`          | boolean      | false    | Bật chế độ lập kế hoạch |
| `subagent_enabled`   | boolean      | false    | Cho phép sub-agent      |
| `web_search_enabled` | boolean      | false    | Cho phép tìm kiếm web   |
| `recursion_limit`    | integer      | 100      | Giới hạn số bước xử lý  |

---

# Ví dụ gọi API bằng CURL

```bash id="vkp3z5"
curl -X 'POST' \
  'http://10.0.128.20:8005/api/chat/stream' \
  -H 'accept: */*' \
  -H 'Content-Type: application/json' \
  -d '{
  "message": "ồ, thực thi lại nhé",
  "bot_id": "string7",
  "web_search_enabled": false,
  "message_id": "string",
  "answer_id": "string",
  "thread_id": "string7",
  "unit_invoices": "VP",
  "mst": "demohoadon123",
  "token_authorization": "SGJtZ3ZsdDhmTTF4eGE4R0VSRHFNb0JZbkhOZVJ6VVV4SDROOXNlQURlST06QURNSU5JU1RSQVRPUjo2MzkxMzg0NTAyMTYzODMyNDI6VlA=;VP",
  "thinking_enabled": false,
  "plan_mode": true,
  "subagent_enabled": false,
  "recursion_limit": 100,
  "agent_name": null
}'
```

---

# SSE Events

API trả dữ liệu theo chuẩn SSE (Server-Sent Events).

## 1. event: message

Đây là event quan trọng nhất, chứa nội dung phản hồi chính từ AI.

### AI Response

```text id="ehv8xn"
event: message
data: {
  "type": "ai",
  "content": "Đây là nội dung phản hồi từ hệ thống",
  "id": "msg_001"
}
```

> Nội dung trả lời chính của hệ thống nằm tại:
>
> * `event = message`
> * `type = ai`
> * dữ liệu trong trường `content`

---

### Tool Response

```text id="q4d8i4"
event: message
data: {
  "type": "tool",
  "name": "fetch_invoices",
  "content": "Kết quả trả về từ tool"
}
```

---

## 2. event: tool_call

Thông báo hệ thống đang gọi tool xử lý.

```text id="d2e0xk"
event: tool_call
data: {
  "tool_calls": [
    {
      "name": "fetch_invoices",
      "args": {
        "mst": "demohoadon123"
      }
    }
  ]
}
```

---

## 3. event: values

Trạng thái cuối cùng của phiên làm việc.

```text id="n0zj5q"
event: values
data: {
  "title": "Báo cáo hóa đơn tháng 4"
}
```

---

## 4. event: end

Thông báo kết thúc luồng dữ liệu.

```text id="8j1vfx"
event: end
data: {
  "usage": {
    "total_tokens": 1234
  },
  "request_id": "req_001"
}
```

---

## 5. event: error

Thông báo lỗi trong quá trình xử lý.

```text id="2gr3eu"
event: error
data: {
  "error": "Internal server error"
}
```

---

# Lưu ý quan trọng

* Trường `agent_name` bắt buộc luôn truyền `null`.
* `bot_id` là định danh user sử dụng hệ thống và không được sử dụng trùng lặp giữa nhiều người dùng.
* Nội dung trả lời chính của AI nằm trong:

  * `event: message`
  * `type: ai`
  * `content`
* API sử dụng cơ chế streaming nên client cần hỗ trợ đọc SSE realtime.
* `thread_id` nên được giữ cố định trong cùng một cuộc hội thoại để duy trì ngữ cảnh xử lý.
