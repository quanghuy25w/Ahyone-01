# AHYONE-01 — Báo cáo Hoàn thành Tiểu mốc B7.2 (Trích xuất Hồ sơ Tách biệt `Q1=1B` & Xác nhận Tường minh `Q2=2A`)

- **Ngày thực hiện:** `2026-12-26`
- **Tiểu mốc:** `B7.2 — Profile Extraction and Explicit Consent`
- **Căn cứ thiết kế:** `D-12` (`Q1 = 1B`, `Q2 = 2A`), `DOCX §11`.

## 1. Thành phần đã triển khai theo quy trình TDD (`RED → GREEN`)

1. **Bộ trích xuất hồ sơ tách biệt (`agent/memory.py` — `Q1 = 1B`):**
   - Định nghĩa hằng chỉ thị cô lập `PROFILE_EXTRACTION_PROMPT_VI` (tách biệt hoàn toàn khỏi `SYSTEM_PROMPT_VI` đóng băng; có hàm `profile_extraction_prompt_sha256()` phục vụ manifest đóng băng B8) và schema đơn `PROFILE_EXTRACTION_TOOLS` (`extract_user_profile`).
   - Giữ nguyên 100% registry chính 12 công cụ trong `agent/registry.py` (không thêm `propose_profile`).
   - Hàm `extract_and_stage_candidates()` chỉ nhận `raw_direct_user_turn` khi `task_tainted == False`; không bao giờ nhận nội dung tệp, web, clipboard, `ToolResult` hay lịch sử văn bản LLM.
   - Bổ sung bộ lọc ý định và quyền sở hữu ở tầng Python (`has_profile_intent_signal`, `validate_candidate_intent_and_ownership`): chặn câu lệnh thao tác tệp thông thường không có ý định lưu hồ sơ, chặn đoạn trích dẫn từ tệp/web/tài liệu ngoài (`quoted_or_external_content`), chặn phát biểu về người thứ ba (`third_party_subject`), và bắt buộc giá trị đề xuất phải có căn cứ thực tế trong câu người dùng (`value_not_grounded`).
2. **Luồng xác nhận tường minh bằng tiếng Việt (`Q2 = 2A`):**
   - `build_profile_confirm_prompt_vi()`, `parse_profile_confirmation_response()`, `resolve_candidate_confirmation()` tách biệt hoàn toàn với `ApprovalGate` R2.
   - Hiển thị rõ giá trị cũ và mới (`"Thuộc tính '<attr>' đang là '<old>', đổi thành '<new>'?"`) khi có xung đột với mục `confirmed` hiện có.
   - Chỉ câu trả lời khẳng định tường minh (`"Có"`, `"co"`, `"yes"`, `"y"`) mới nâng `candidate -> confirmed`; câu trả lời phủ định hoặc mơ hồ/không hợp lệ từ chối và xóa `candidate`; ngắt `KeyboardInterrupt`/EOF, `TimeoutError`, lỗi DB hoặc khởi động lại ứng dụng không bao giờ âm thầm xác nhận `candidate`.
3. **Kiểm thử TDD (`tests/test_memory.py`):**
   - Xác nhận `RED` (`3 failed`) trước khi cài đặt, sau đó đạt `GREEN` trên toàn bộ 10 tình huống trích xuất và toàn bộ các nhánh xác nhận khẳng định / phủ định / mơ hồ / ngắt giữa chừng / khởi động lại.

## 2. Kết quả Kiểm thử Toàn bộ

- Lệnh kiểm thử mục tiêu: `.\.venv\Scripts\python.exe -m pytest tests/test_memory.py -v` → **`9 passed in 0.49s`** (mã thoát `0`).
- Lệnh kiểm thử toàn bộ trên Windows: `.\.venv\Scripts\python.exe -m pytest -v` → **`388 passed in 85.87s`** (mã thoát `0`).
