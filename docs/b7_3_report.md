# AHYONE-01 — Báo cáo Hoàn thành Tiểu mốc B7.3 (Tích hợp Ngữ cảnh Hồ sơ `Q4=4A` & Giao diện CLI Tiếng Việt)

- **Ngày thực hiện:** `2026-12-26`
- **Tiểu mốc:** `B7.3 — CLI and Profile Context Integration`
- **Căn cứ thiết kế:** `D-12` (`Q1 = 1B`, `Q2 = 2A`, `Q4 = 4A`), `DOCX §6.2`, `§11`, `§14.1`.

## 1. Thành phần đã triển khai theo quy trình TDD (`RED → GREEN`)

1. **Tin nhắn `system` tham chiếu tách biệt có giới hạn (`agent/memory.py` & `agent/loop.py` — `Q4 = 4A`):**
   - Giữ hằng `SYSTEM_PROMPT_VI` bất biến từng byte (`sha256 = 537c62a159c74d0f194baf8bb3c79e684f0ec6d0e9b2602d954fc348e1316fd8`).
   - `build_confirmed_profile_system_message()` chỉ trích xuất các bản ghi `status = 'confirmed'`, kiểm tra lại từng giá trị qua `validate_and_normalize_attribute_value` trước khi dựng chuỗi, đóng khung rõ là dữ liệu tham chiếu sở thích người dùng (không ghi đè chính sách hệ thống, schema công cụ, mức rủi ro, luật taint, hay yêu cầu khác mà người dùng nêu rõ trong lượt hiện tại) và giới hạn độ dài `MAX_PROFILE_SYSTEM_MESSAGE_CHARS = 640`.
   - `run_task(..., profile_context_message=...)` chèn tin nhắn `role="system"` thứ hai riêng biệt khi có hồ sơ `confirmed` và cộng độ dài vào `used_context_chars` ngay từ đầu tác vụ, dừng an toàn với `failed(context_too_large)` nếu tổng ngữ cảnh vượt `MAX_TOTAL_CONTEXT_CHARS = 4500`.
2. **Giao diện quản lý hồ sơ tiếng Việt trên `cli.py`:**
   - Bổ sung cờ `--memory {on,off}` (mặc định `on`) và tham số `memory_enabled: bool = True`.
   - Hỗ trợ đầy đủ các thao tác bằng tiếng Việt: xem hồ sơ (`/ho-so`), xem ứng viên đang chờ (`/ho-so cho`), xác nhận ứng viên (`/ho-so duyet <thuộc_tính>`), từ chối ứng viên (`/ho-so tu-choi <thuộc_tính>`), thay thế giá trị đã xác nhận qua câu hỏi xung đột, xóa một thuộc tính (`/xoa-ho-so <thuộc_tính>`) và xóa toàn bộ hồ sơ (`/xoa-ho-so --tat-ca`).
   - Cô lập tuyệt đối bộ đệm `raw_direct_user_turn`: chỉ truyền dòng người dùng vừa gõ trực tiếp (`user_input` / `once_prompt`), không bao giờ truyền câu hỏi `ask_user` hay văn bản do LLM sinh ra vào bộ trích xuất hồ sơ.
   - Xử lý an toàn cơ sở dữ liệu hồ sơ bị hỏng hoặc không khả dụng: hiển thị cảnh báo tiếng Việt rõ ràng và tiếp tục thực thi tác vụ không có ngữ cảnh hồ sơ thay vì làm đổ vỡ phiên CLI.

## 2. Kết quả Kiểm thử Toàn bộ

- Lệnh kiểm thử mục tiêu: `.\.venv\Scripts\python.exe -m pytest tests/test_loop.py tests/test_cli.py -v` → **`44 passed in 0.77s`** (mã thoát `0`).
- Lệnh `.\.venv\Scripts\python.exe cli.py --help` → mã thoát `0`.
- Lệnh kiểm thử toàn bộ trên Windows: `.\.venv\Scripts\python.exe -m pytest -v` → **`392 passed in 86.07s`** (mã thoát `0`).
