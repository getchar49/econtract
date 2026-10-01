import pytest
from deerflow.tools.builtins.search_contract_information_tool import (
    process_contract_data,
    process_received_contract_data,
)

def test_process_contract_data_success():
    raw_json = {
        "content": [
            {
                "id": 123,
                "name": "Hợp đồng lao động",
                "contract_no": "HD12345",
                "status": "Hoàn thành",
                "ignored_list": [1, 2, 3],
                "ignored_dict": {"key": "value"}
            }
        ]
    }
    
    result = process_contract_data(raw_json)
    
    assert "Tài liệu 1" in result
    assert "ID tài liệu: 123" in result
    assert "Tên tài liệu: Hợp đồng lao động" in result
    assert "Số hợp đồng: HD12345" in result
    assert "Trạng thái: Hoàn thành" in result
    # Đảm bảo các field list/dict bị loại bỏ
    assert "ignored_list" not in result
    assert "ignored_dict" not in result
    assert "https://econtractdev.mobifone.ai/main/form-contract/detail/393113" in result

def test_process_contract_data_empty():
    result = process_contract_data({"content": []})
    assert result == "Không tìm thấy tài liệu nào."

def test_process_received_contract_data_success():
    raw_json = {
        "content": [
            {
                "id": 456,
                "name": "Nguyễn Văn A",
                "role": "Người ký",
                "status": "Chờ ký",
                "sign_type": [{"name": "Ký điện tử"}],
                "ignored_list": [1, 2],
                "participant": {
                    "contract": {
                        "id": 789,
                        "name": "Hợp đồng dịch vụ",
                        "status": "Đang xử lý",
                        "ignored_dict": {"x": "y"}
                    }
                }
            }
        ]
    }
    
    result = process_received_contract_data(raw_json)
    
    assert "Tài liệu đã nhận 1" in result
    assert "ID bản ghi: 456" in result
    assert "Tên người xử lý: Nguyễn Văn A" in result
    assert "Vai trò: Người ký" in result
    assert "Trạng thái xử lý: Chờ ký" in result
    assert "Loại ký: Ký điện tử" in result
    assert "ID tài liệu: 789" in result
    assert "Tên tài liệu: Hợp đồng dịch vụ" in result
    assert "Trạng thái: Đang xử lý" in result
    # Đảm bảo các field list/dict bị loại bỏ
    assert "ignored_list" not in result
    assert "ignored_dict" not in result
    assert "https://econtractdev.mobifone.ai/main/form-contract/detail/789" in result

def test_process_received_contract_data_empty():
    result = process_received_contract_data({"content": []})
    assert result == "Không tìm thấy tài liệu nào."
