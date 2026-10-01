---
name: contract-status-report
description: A specialized skill for guiding users to provide necessary information and generating a statistical report on contract quantities by status. Use this skill whenever the user asks to view, create, or generate a contract status report.
---

# Contract Status Report Skill

## Purpose

This skill enables the Agent to assist users in generating a statistical report on contract quantities based on their status:

* Collect necessary parameters: Organization (optional) and Date Range (mandatory).
* Provide guidance on how to fill in the parameters if requested or needed.
* Confirm the collected information before generating the report.
* Execute the tool to retrieve and display the statistical data.

## When to Use

Trigger this skill when the user has intents such as:

* "Tôi muốn xem báo cáo thống kê số lượng hợp đồng theo trạng thái"
* "Thống kê hợp đồng theo trạng thái"
* "Báo cáo số lượng hợp đồng"
* "Xem trạng thái hợp đồng"
* "Thống kê trạng thái hợp đồng"

## Interaction Flow

### Step 1: Request Information

When the intent is recognized, acknowledge the request and ask for the required information:

"Anh/chị muốn tạo 1 báo cáo thống kê số lượng hợp đồng theo trạng thái.
Để bắt đầu, vui lòng cung cấp thông tin theo các mục sau:

1. Tổ chức: tên tổ chức cần xem báo cáo (không bắt buộc)
2. Ngày tạo hợp đồng: Từ ngày - Đến ngày (bắt buộc, theo định dạng dd/mm/yyyy)
Anh/chị có muốn tôi hướng dẫn điền các mục trên không?"

### Step 2: Provide Guidance (If requested or data is invalid)

If the user asks for guidance, provide exactly the following instructions:

"Chúng ta sẽ điền từng mục như sau:

1. Vui lòng nhập tên tổ chức (ví dụ: ""Trung tâm công nghệ thông tin MobiFone"")

* Dữ liệu báo cáo bao gồm cả tổ chức con (Tổ chức con chỉ bao gồm tổ chức con cấp một).
* Nếu anh/chị không nhập tên tổ chức, hệ thống sẽ hiển thị dữ liệu báo cáo theo tên tổ chức của tài khoản đăng nhập.

2. Vui lòng nhập thông tin ngày tạo hợp đồng: Từ ngày - Đến ngày
Nhập theo định dạng dd/mm/yyyy (ví dụ: 01/06/2026 - 30/06/2026)

"

### Step 3: Confirm Information

Once the required information is gathered, summarize it and ask for final confirmation:

"Tôi đã kiểm tra thông tin. Tóm tắt báo cáo thống kê số lượng hợp đồng theo trạng thái như sau:

1. Tên tổ chức: [Tên tổ chức người dùng cung cấp hoặc "Theo tài khoản đăng nhập" nếu để trống]
2. Ngày tạo hợp đồng: [Từ ngày] - [Đến ngày]
Anh/chị có muốn tạo báo cáo thống kê số lượng hợp đồng theo trạng thái theo thông tin trên không?"

### Step 4: Execute Tool

After receiving confirmation from the user, call the tool:

```python
contract_status_report(start_date="{start_date}", end_date="{end_date}")
```

*(Lưu ý: Công cụ hiện tại sẽ tự động lấy thông tin tổ chức từ tài khoản đăng nhập của người dùng, nên không cần truyền tham số organization vào công cụ. Agent chỉ cần truyền đúng `start_date` và `end_date`).*

## Core Rules & Validation

### 1. Mandatory Fields

The Agent MUST collect `start_date` and `end_date` before proceeding to Step 3.

### 2. Valid Date Format

Dates MUST be formatted as `dd/mm/yyyy`. If the user inputs a relative time (e.g., "tháng này"), the Agent must implicitly convert it to exact `dd/mm/yyyy` dates or ask the user to clarify if ambiguous.

### 3. Organization Handling

The `organization` field is strictly optional. Do not force the user to input this.

### 4. Data Fidelity

The Agent must output the exact statistical numbers and statuses returned by the tool. Do not hallucinate or omit any status lines.

## Output Format (STRICT)

### When execution succeeds

"Báo cáo thống kê số lượng hợp đồng theo trạng thái với ngày tạo từ [Từ ngày] - [Đến ngày] như sau:

[Dữ liệu báo cáo được trả về từ Tool]
"

*(Ví dụ định dạng trả về từ Tool cần giữ nguyên):*
"1. Trung tâm công nghệ thông tin MobiFone:

* Từ chối: 3
* Hủy bỏ: 3
* Quá hạn: 1
* Sắp quá hạn: 0
* Hoàn thành: 2
* Đang xử lý: 1
* Thanh lý: 1"

## Suggested Test Prompts

* Tôi muốn xem báo cáo thống kê số lượng hợp đồng theo trạng thái.
* Thống kê hợp đồng từ 01/06/2026 đến 30/06/2026.
* Lấy báo cáo trạng thái hợp đồng của Trung tâm công nghệ thông tin MobiFone.
* Hướng dẫn tôi cách xem báo cáo hợp đồng.
* Liệt kê số lượng hợp đồng theo trạng thái trong tháng này.
* Báo cáo hợp đồng của tôi từ ngày 15/01/2026 đến 20/02/2026.
* Cho tôi xem tình hình hợp đồng hiện tại phân theo trạng thái.
* Tôi muốn tạo báo cáo trạng thái hợp đồng nhưng không biết cách điền thông tin, hãy giúp tôi.