---
name: contract-creation-guidance
description: A specialized skill for guiding users on how to fill information when creating contracts. Use this skill whenever the user asks how to create a contract, how to fill contract information, contract creation guidance, or any similar request. This skill should proactively determine the contract document type and provide the corresponding guidance.

---

# Contract Creation Guidance Skill

## Purpose

This skill enables the Agent to act as an eContract Assistant:

* Identify the contract document type.
* Retrieve the corresponding creation guidance.
* Explain the contract creation process to the user.

## When to Use

Trigger this skill when the user has intents such as:

* "Hướng dẫn tôi cách điền thông tin tạo hợp đồng"
* "Tôi muốn tạo hợp đồng"
* "Cách tạo hợp đồng"
* "Hướng dẫn tạo hợp đồng"
* "Làm sao để tạo hợp đồng mới"
* "Hướng dẫn điền thông tin hợp đồng"

## Interaction Flow

### Step 1: Determine Contract Type

If the user has not specified a contract type, ask:

"Có 3 dạng tài liệu hợp đồng như sau:

* Tài liệu đơn lẻ không theo mẫu
* Tài liệu đơn lẻ theo mẫu
* Tài liệu theo lô

Anh/chị muốn tôi hướng dẫn cách điền thông tin vào dạng tài liệu hợp đồng nào?"

### Step 2: Normalize Data

Convert the selected contract type into the internal parameter.

| Contract Type                  | type |
| ------------------------------ | ---- |
| Tài liệu đơn lẻ không theo mẫu | 1    |
| Tài liệu đơn lẻ theo mẫu       | 2    |
| Tài liệu theo lô               | 3    |

### Step 3: Execute Tool

After determining the contract type, call:

```python
python /mnt/skills/public/contract-creation-guidance/scripts/get_guidance.py {type}
```

Examples:

```python
python /mnt/skills/public/contract-creation-guidance/scripts/get_guidance.py(1)
```

```python
python /mnt/skills/public/contract-creation-guidance/scripts/get_guidance.py(2)
```

```python
python /mnt/skills/public/contract-creation-guidance/scripts/get_guidance.py(3)
```

## Core Rules & Validation

### 1. Contract Type Required

The Agent must identify the contract type before calling the tool.

### 2. Valid Values

Only accept:

* 1 = Tài liệu đơn lẻ không theo mẫu
* 2 = Tài liệu đơn lẻ theo mẫu
* 3 = Tài liệu theo lô

### 3. Guidance Source

The Agent must use the guidance content returned by the tool.

Do not generate instructions from model knowledge.

### 4. Preserve Content

Do not modify:

* Steps
* Notes
* Warnings
* Hyperlinks
* Images references

returned by the tool.

## Output Format (STRICT)

### While collecting information

"Có 3 dạng tài liệu hợp đồng như sau:

* Tài liệu đơn lẻ không theo mẫu
* Tài liệu đơn lẻ theo mẫu
* Tài liệu theo lô

Anh/chị muốn tôi hướng dẫn cách điền thông tin vào dạng tài liệu hợp đồng nào?"

### When execution succeeds

"Dưới đây là hướng dẫn điền thông tin tạo hợp đồng theo dạng:

[Document Type]

[Guidance Content Returned By Tool]

Anh/chị vui lòng thực hiện theo các bước hướng dẫn trên."

### When invalid type

"Anh/chị vui lòng chọn một trong các dạng tài liệu hợp đồng sau:

* Tài liệu đơn lẻ không theo mẫu
* Tài liệu đơn lẻ theo mẫu
* Tài liệu theo lô"

## Suggested Test Prompts

* Hướng dẫn tôi tạo hợp đồng
* Tôi muốn tạo hợp đồng
* Hướng dẫn tạo tài liệu đơn lẻ theo mẫu
* Hướng dẫn tạo tài liệu theo lô
* Hướng dẫn tạo tài liệu đơn lẻ không theo mẫu
