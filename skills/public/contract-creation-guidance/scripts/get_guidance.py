import argparse
import json
from typing import Dict

GUIDANCE_MAPPING = {
    "1": """
- **Thêm mới Tài liệu đơn lẻ không theo mẫu**

Tại màn hình Dashboard, người dùng chọn **Tạo ngay**

- **Bước 1: Nhập thông tin hợp đồng**
- Người dùng nhập các thông tin cho hợp đồng bao gồm:
- Chọn file hợp đồng \* dạng **DOCX, PDF, XLS, XLSX, PNG, JPG, JPEG** đã được soạn thảo sẵn và bắt buộc phải có file này.
- Tên tài liệu \*: Trường thông tin này là trường bắt buộc nhập.
- Số tài liệu: Trường thông tin này không bắt buộc nhập.
- File đính kèm: Tải các file có liên quan đến hợp đồng để cung cấp thêm thông tin cho người trong luồng ký. Trường thông tin này là không bắt buộc.
- Tài liệu liên quan: Người dùng có thể chọn các hợp đồng đã hoàn thành do mình tạo ra có liên quan đến hợp đồng đang tạo. Trường thông tin này là không bắt buộc.
- Loại tài liệu: Chọn loại hợp đồng trong danh sách. Trường thông tin này là không bắt buộc.
- Lời nhắn: Nhập lời nhắn muốn gửi đến những người tham gia ký kết hợp đồng. Lời nhắn này sẽ được gửi kèm theo mail khi người trong luồng ký kết nhận được mail thông báo. Trường thông tin này là không bắt buộc.
- Ngày hết hạn ký: Người tạo bắt buộc chọn thông tin ngày hết hạn ký. Nếu hết ngày hết hạn, hợp đồng chưa hoàn thành ký kết thì hợp đồng bị coi là quá hạn và không thể tiếp tục ký kết.
- Ngày hết hiệu lực tài liệu:
- Cấu hình chữ ký: cho phép người dùng bật/tắt chế độ ẩn ngày ký trong chữ ký điện tử.
- Sau khi nhập các thông tin cơ bản của hợp đồng, nhấn button Tiếp theo để chuyển sang bước kế tiếp.
- **Bước 2: Xác định người ký**
- Nhập thông tin những người tham gia trong luồng ký thuộc tổ chức của tôi bao gồm:
- **Người xem xét:** Nhập đầy đủ các trường Họ tên, Email.
- Nếu trong luồng ký không có sự tham gia của người xem xét có thể nhấn vào button Xóa để xóa bỏ.
- Nếu muốn thêm người xem xét thì nhấn vào button Thêm người xem xét để thêm.
- Nếu chọn Đăng nhập bằng số điện thoại thì bắt buộc nhập thông tin Số điện thoại thay vì nhập thông tin Email.
- **Người ký:** Nhập đầy đủ thông tin các trường Họ tên, Email và Loại ký.
- Nếu muốn thêm người ký thì nhấn vào button Thêm người ký để thêm.
- Nếu trong luồng ký không có sự tham gia của người ký có thể nhấn vào button Xóa để xóa bỏ. Tuy nhiên bắt buộc phải có ít nhất 1 người ký trong tổ chức.
- Nếu chọn Đăng nhập bằng số điện thoại thì bắt buộc nhập thông tin Số điện thoại thay vì nhập thông tin Email.
- **Văn thư:** Nhập đầy đủ thông tin các trường Họ tên, Email và loại ký.
- Nếu muốn thêm văn thư thì nhấn vào button Thêm văn thư để thêm.
- Nếu trong luồng ký không có sự tham gia của văn thư có thể nhấn vào button Xóa để xóa bỏ.
- Nhập thông tin những người tham gia trong luồng ký của đối tác - tổ chức bao gồm:
- **Người điều phối:** Trong trường hợp người tạo hợp đồng không nắm được thông tin những người tham gia trong luồng ký của đối tác thì bắt buộc phải nhập thông tin người điều phối, người này sẽ có quyền nhập thông tin những người trong luồng ký của bên họ.
- Thông tin người điều phối bao gồm: Họ tên, Email.
- Nếu muốn thêm người điều phối thì nhấn vào button Thêm người điều phối để thêm. Tuy nhiên chỉ được thêm tối đa 1 người điều phối.
- Nếu trong luồng ký không có sự tham gia của người điều phối có thể nhấn vào button Xóa để xóa bỏ.
- **Người xem xét:** Nhập đầy đủ các trường Họ tên, Email.
- Nếu muốn thêm người xem xét thì nhấn vào button Thêm người xem xét để thêm.
- Nếu trong luồng ký không có sự tham gia của người xem xét có thể nhấn vào button Xóa để xóa bỏ.
- Nếu chọn Đăng nhập bằng số điện thoại thì bắt buộc nhập thông tin Số điện thoại thay vì nhập thông tin Email.
- **Người ký:** Nhập đầy đủ thông tin các trường Họ tên, Email và Loại ký.
- Nếu muốn thêm người ký thì nhấn vào button Thêm người ký để thêm.
- Nếu trong luồng ký không có sự tham gia của người ký có thể nhấn vào button Xóa để xóa bỏ. Tuy nhiên bắt buộc phải có ít nhất 1 người ký trong tổ chức.
- Nếu chọn Đăng nhập bằng số điện thoại thì bắt buộc nhập thông tin Số điện thoại thay vì nhập thông tin Email.
- **Văn thư:** Nhập đầy đủ thông tin các trường Họ tên, Email và loại ký.
- Nếu muốn thêm văn thư thì nhấn vào button Thêm văn thư để thêm.
- Nếu trong luồng ký không có sự tham gia của văn thư có thể nhấn vào button Xóa để xóa bỏ.
- Nhập thông tin những người tham gia trong luồng ký của đối tác - cá nhân bao gồm:
- **Người ký:** Nhập đầy đủ thông tin các trường Họ tên, Email và Loại ký.
- Nếu muốn thêm người ký thì nhấn vào button Thêm người ký để thêm.
- Nếu trong luồng ký không có sự tham gia của người ký có thể nhấn vào button Xóa để xóa bỏ. Tuy nhiên bắt buộc phải có ít nhất 1 người ký trong tổ chức.
- Nếu chọn Đăng nhập bằng số điện thoại thì bắt buộc nhập thông tin Số điện thoại thay vì nhập thông tin Email.
- Sau khi nhập các thông tin luồng ký, nhấn button Tiếp theo để chuyển sang bước kế tiếp.
- **Bước 3: Thiết kế hợp đồng, thêm ô dữ liệu điền thông tin và chữ ký.**
- Thiết kế ô dữ liệu: Người dùng thực hiện kéo thả ô dữ liệu vào vị trí mong muốn trong file hợp đồng và thực hiện nhập các thuộc tính cho ô dữ liệu đó bao gồm: Tên trường, người nhập. Mỗi ô dữ liệu cần phải được gán cho một người nằm trong luồng ký kết, không được để trống.
- Thiết kế ô ký:
- Người dùng thực hiện kéo thả ô ký vào vị trí mong muốn trong file hợp đồng và thực hiện gán ô ký đó cho người có chức năng ký cho hợp đồng. Số lượng ô ký ảnh và ký số phải đúng và đủ như đã tạo ở bước trước đó.
- Mỗi ô ký cần phải được gán cho một người nằm trong luồng ký kết, không được để trống.
- Nếu trong hợp đồng xác định được người xử lý đầu tiên (không tính người điều phối, chỉ xét đến người xem xét, người ký, văn thư, nếu người đầu tiên xử lý không có từ 2 người xử lý cùng lúc được coi là xác định được người xử lý đầu tiền) và trong hợp đồng có kéo vào ô text/ô số hợp đồng 🡪 Hệ thống hiển thị checkbox Cho phép người xử lý đầu tiên được chỉnh sửa tất cả ô text/ô tiền.
- Khi check vào checkbox: người đầu tiên được phép xử lý (nhưng không bắt buộc) toàn bộ ô text/ô tiền được gán cho người tạo và người xử lý sau.
- Khi không check vào checkbox: Người đầu tiên không được phép xử lý ô text của người ký sau hoặc người tạo, họ chỉ xử lý ô text được gán cho chính mình.
- Sau khi nhập đầy đủ các thông tin, nhấn button Tiếp theo để chuyển sang bước kế tiếp.
- **Chú ý:** _Với 1 đối tượng ký, bắt buộc gán một ô ký. Với những hợp đồng có hình thức ký USB Token, HSM, Chứng thư số server, SIM PKI, eKYC, Ký ảnh và OTP cho phép người dùng gán một hoặc nhiều ô ký cho người xử lý. Các hình thức ký Remote Signning, USB Token BCY chỉ cho phép gán 1 ô ký cho người xử lý._
- **Bước 4: Xác nhận và hoàn tất**
- Người dùng kiểm tra lại toàn bộ thông tin của hợp đồng, sau đó nhấn vào button Hoàn thành để kết thúc việc tạo hợp đồng.
- CC tài liệu tới: Hiển thị thông tin người dùng sẽ nhận hợp đồng khi hợp đồng hoàn thành. Người dùng nhập vào thông tin email, các email phân cách nhau bởi dấu ",".
""",
"2": """
Tại màn hình Dashboard, người dùng chọn **Tạo ngay**

- **Bước 1: Nhập thông tin hợp đồng**
- Người dùng nhập các thông tin cho hợp đồng bao gồm:
- Mẫu tài liệu **\***: Chọn mẫu tài liệu trong danh sách. Trường thông tin này là trường bắt buộc nhập.
- Tên tài liệu \*: Trường thông tin này là trường bắt buộc nhập.
- Số tài liệu: Trường thông tin này không bắt buộc nhập.
- File đính kèm: Tải các file có liên quan đến hợp đồng để cung cấp thêm thông tin cho người trong luồng ký. Trường thông tin này là không bắt buộc.
- Loại tài liệu: Chọn loại hợp đồng trong danh sách. Trường thông tin này là không bắt buộc.
- Tài liệu liên quan: Người dùng có thể chọn các hợp đồng đã hoàn thành do mình tạo ra có liên quan đến hợp đồng đang tạo. Trường thông tin này là không bắt buộc.
- Ngày hết hạn ký: Người tạo bắt buộc chọn thông tin ngày hết hạn ký. Nếu hết ngày hết hạn, hợp đồng chưa hoàn thành ký kết thì hợp đồng bị coi là quá hạn và không thể tiếp tục ký kết.
- Ngày hết hiệu lực tài liệu:
- Lời nhắn: Nhập lời nhắn muốn gửi đến những người tham gia ký kết hợp đồng. Lời nhắn này sẽ được gửi kèm theo mail khi người trong luồng ký kết nhận được mail thông báo. Trường thông tin này là không bắt buộc.
- Cấu hình chữ ký: cho phép người dùng bật/tắt chế độ ẩn ngày ký trong chữ ký điện tử.
- Sau khi nhập các thông tin cơ bản của hợp đồng, nhấn button Tiếp theo để chuyển sang bước kế tiếp.
- **Bước 2: Xác định người ký**
- Nhập thông tin những người tham gia trong luồng ký thuộc tổ chức của tôi bao gồm:
- **Người xem xét:** Nhập đầy đủ các trường Họ tên, Email.
- Nếu trong luồng ký không có sự tham gia của người xem xét có thể nhấn vào button Xóa để xóa bỏ.
- Nếu muốn thêm người xem xét thì nhấn vào button Thêm người xem xét để thêm.
- Nếu chọn Đăng nhập bằng số điện thoại thì bắt buộc nhập thông tin Số điện thoại thay vì nhập thông tin Email.
- **Người ký:** Nhập đầy đủ thông tin các trường Họ tên, Email và Loại ký.
- Nếu muốn thêm người ký thì nhấn vào button Thêm người ký để thêm.
- Nếu trong luồng ký không có sự tham gia của người ký có thể nhấn vào button Xóa để xóa bỏ. Tuy nhiên bắt buộc phải có ít nhất 1 người ký trong tổ chức.
- Nếu chọn Đăng nhập bằng số điện thoại thì bắt buộc nhập thông tin Số điện thoại thay vì nhập thông tin Email.
- **Văn thư:** Nhập đầy đủ thông tin các trường Họ tên, Email và loại ký.
- Nếu muốn thêm văn thư thì nhấn vào button Thêm văn thư để thêm.
- Nếu trong luồng ký không có sự tham gia của văn thư có thể nhấn vào button Xóa để xóa bỏ.
- Nhập thông tin những người tham gia trong luồng ký của đối tác - tổ chức bao gồm:
- **Người điều phối:** Trong trường hợp người tạo hợp đồng không nắm được thông tin những người tham gia trong luồng ký của đối tác thì bắt buộc phải nhập thông tin người điều phối, người này sẽ có quyền nhập thông tin những người trong luồng ký của bên họ.
- Thông tin người điều phối bao gồm: Họ tên, Email.
- Nếu muốn thêm người điều phối thì nhấn vào button Thêm người điều phối để thêm. Tuy nhiên chỉ được thêm tối đa 1 người điều phối.
- Nếu trong luồng ký không có sự tham gia của người điều phối có thể nhấn vào button Xóa để xóa bỏ.
- **Người xem xét:** Nhập đầy đủ các trường Họ tên, Email.
- Nếu muốn thêm người xem xét thì nhấn vào button Thêm người xem xét để thêm.
- Nếu trong luồng ký không có sự tham gia của người xem xét có thể nhấn vào button Xóa để xóa bỏ.
- Nếu chọn Đăng nhập bằng số điện thoại thì bắt buộc nhập thông tin Số điện thoại thay vì nhập thông tin Email.
- **Người ký:** Nhập đầy đủ thông tin các trường Họ tên, Email và Loại ký.
- Nếu muốn thêm người ký thì nhấn vào button Thêm người ký để thêm.
- Nếu trong luồng ký không có sự tham gia của người ký có thể nhấn vào button Xóa để xóa bỏ. Tuy nhiên bắt buộc phải có ít nhất 1 người ký trong tổ chức.
- Nếu chọn Đăng nhập bằng số điện thoại thì bắt buộc nhập thông tin Số điện thoại thay vì nhập thông tin Email.
- **Văn thư:** Nhập đầy đủ thông tin các trường Họ tên, Email và loại ký.
- Nếu muốn thêm văn thư thì nhấn vào button Thêm văn thư để thêm.
- Nếu trong luồng ký không có sự tham gia của văn thư có thể nhấn vào button Xóa để xóa bỏ.
- Nhập thông tin những người tham gia trong luồng ký của đối tác - cá nhân bao gồm:
- **Người ký:** Nhập đầy đủ thông tin các trường Họ tên, Email và Loại ký.
- Nếu muốn thêm người ký thì nhấn vào button Thêm người ký để thêm.
- Nếu trong luồng ký không có sự tham gia của người ký có thể nhấn vào button Xóa để xóa bỏ. Tuy nhiên bắt buộc phải có ít nhất 1 người ký trong tổ chức.
- Nếu chọn Đăng nhập bằng số điện thoại thì bắt buộc nhập thông tin Số điện thoại thay vì nhập thông tin Email.
- Sau khi nhập các thông tin luồng ký, nhấn button Tiếp theo để chuyển sang bước kế tiếp.
- **Bước 3: Thiết kế hợp đồng, thêm ô dữ liệu điền thông tin và chữ ký.**
- Thiết kế ô dữ liệu: Người dùng thực hiện kéo thả ô dữ liệu vào vị trí mong muốn trong file hợp đồng và thực hiện nhập các thuộc tính cho ô dữ liệu đó bao gồm: Tên trường, người nhập. Mỗi ô dữ liệu cần phải được gán cho một người nằm trong luồng ký kết, không được để trống.
- Thiết kế ô ký:
- Người dùng thực hiện kéo thả ô ký vào vị trí mong muốn trong file hợp đồng và thực hiện gán ô ký đó cho người có chức năng ký cho hợp đồng. Số lượng ô ký ảnh và ký số phải đúng và đủ như đã tạo ở bước trước đó.
- Mỗi ô ký cần phải được gán cho một người nằm trong luồng ký kết, không được để trống.
- Nếu trong hợp đồng xác định được người xử lý đầu tiên (không tính người điều phối, chỉ xét đến người xem xét, người ký, văn thư, nếu người đầu tiên xử lý không có từ 2 người xử lý cùng lúc được coi là xác định được người xử lý đầu tiền) và trong hợp đồng có kéo vào ô text/ô số hợp đồng 🡪 Hệ thống hiển thị checkbox Cho phép người xử lý đầu tiên được chỉnh sửa tất cả ô text/ô tiền.
- Khi check vào checkbox: người đầu tiên được phép xử lý (nhưng không bắt buộc) toàn bộ ô text/ô tiền được gán cho người tạo và người xử lý sau.
- Khi không check vào checkbox: Người đầu tiên không được phép xử lý ô text của người ký sau hoặc người tạo, họ chỉ xử lý ô text được gán cho chính mình.
- Sau khi nhập đầy đủ các thông tin, nhấn button Tiếp theo để chuyển sang bước kế tiếp.
- **Chú ý:** _Với 1 đối tượng ký, bắt buộc gán một ô ký. Với những hợp đồng có hình thức ký USB Token, HSM, Chứng thư số server, SIM PKI, eKYC, Ký ảnh và OTP cho phép người dùng gán một hoặc nhiều ô ký cho người xử lý. Các hình thức ký Remote Signning, USB Token BCY chỉ cho phép gán 1 ô ký cho người xử lý._
- **Bước 4: Xác nhận và hoàn tất**
- Người dùng kiểm tra lại toàn bộ thông tin của hợp đồng, sau đó nhấn vào button Hoàn thành để kết thúc việc tạo hợp đồng.
- CC tài liệu tới: Hiển thị thông tin người dùng sẽ nhận hợp đồng khi hợp đồng hoàn thành. Người dùng nhập vào thông tin email, các email phân cách nhau bởi dấu ",".
""",
"3": """
Tại màn hình Dashboard, người dùng chọn **Tạo ngay**

- **Bước 1**: **Nhập thông tin hợp đồng**
- Tên mẫu hợp đồng \*: Chọn mẫu hợp đồng trong danh sách. Trường thông tin này là trường bắt buộc nhập.
- Trường hợp người dùng đã có file excel nhập cho mẫu đã chọn, người dùng chuyển sang bước 2.
- Trường hợp người dùng chưa có file excel nhập theo mẫu đã chọn, người dùng nhấn vào Tải file mẫu để tải xuống file mẫu.
- Nhập excel:
- Sau khi tải file về, người dùng thực hiện nhập thông tin cho các cột trong file. Với những cột có dấu (\*) là mục bắt buộc.
- Mẫu bổ sung trường:
- Cho phép người đầu tiên xử lý ô text:
- True: là cho phép, khi đó người đầu tiên được nhập trước nội dung ô text cho người xử lý sau và được nhập lại ô text người tạo đã nhập.
- False: là không cho phép, khi đó người xử lý đầu tiên chỉ xử lý ô text được gán cho chính mình (nếu có).
- Người CC: cho phép thêm người CC (người nhận hợp đồng) khi hợp đồng hoàn thành. Cho phép nhập vào 1 hoặc nhiều email, phân cách nhau bởi dấu ",".
- Chọn file: Người dùng nhấn vào Tại đây và chọn file vừa nhập.
- Sau khi hoàn tất chọn file, nhấn button Tiếp theo để chuyển sang bước kế tiếp.
- **Bước 2: Xác nhận và hoàn tất**
- Người dùng xác nhận lại thông tin của các hợp đồng bằng cách nhấn vào button chuyển đổi qua lại giữa các hợp đồng.
- Trường hợp bị nhầm lẫn, người dùng có thể chọn Quay lại để thực hiện lại bước 1.
- Trường hợp thông tin đã đúng, người dùng chọn Tiếp theo để kết thúc tạo hợp đồng theo lô.
"""
}

def get_contract_creation_guidance(type_choice: int) -> Dict:
    """
    type:
        1 = Tài liệu đơn lẻ không theo mẫu
        2 = Tài liệu đơn lẻ theo mẫu
        3 = Tài liệu theo lô
    """
    type_choice = str(type_choice).strip()
    if type_choice not in GUIDANCE_MAPPING:
        return {
            "success": False,
            "message": "Loại tài liệu hợp đồng không hợp lệ."
        }

    return GUIDANCE_MAPPING[type_choice]

if __name__ == "__main__":
    # Khởi tạo parser
    parser = argparse.ArgumentParser(description="Script lấy hướng dẫn tạo hợp đồng theo loại.")
    
    # Khai báo argument 'type', ép kiểu int và giới hạn giá trị 1, 2, 3
    parser.add_argument(
        "type", 
        type=int, 
        choices=[1, 2, 3], 
        help="Nhập 1, 2 hoặc 3 tương ứng với loại tài liệu."
    )
    
    # Parse argument từ command line
    args = parser.parse_args()
    
    # Thực thi hàm
    result = get_contract_creation_guidance(args.type)
    
    # In kết quả ra màn hình
    print(result)