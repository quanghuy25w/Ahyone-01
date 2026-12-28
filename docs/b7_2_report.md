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


---

## Phụ lục Kiểm toán Độc lập B1–B8 (Cập nhật ngày 2026-12-28 — Không sửa đổi kết quả lịch sử ở trên)

- **Phân biệt kết quả:** Nội dung phía trên là báo cáo lịch sử gốc của Mốc B7.2; mục này bổ sung kết quả tái xác minh ngày `2026-12-28`.
- **Commit SHA được kiểm toán:** `77ff323b8d378a006c4d7dccf77ecf2a06b2fdf8` (nhánh `main`; thẻ `core` tại `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26`).
- **Lệnh xác minh thực tế & Thời gian chạy:**
  - `.\.venv\Scripts\python.exe -m pytest -v` (3 lần tuần tự độc lập ngày `2026-12-28`, `14:54:03`–`15:00:11 +07:00`, bao gồm `tests/test_memory_b7_2.py`): cả 3 lần đạt `406 passed`, `0 failed`, `0 skipped` (`60.93s`, `59.13s`, `59.61s`, mã thoát `0`).
  - Xác minh trích xuất tách biệt, kiểm chứng bằng chứng nguyên văn, chặn nguồn không tin cậy (nội dung tệp, nội dung web, kết quả công cụ, clipboard/trích dẫn bên thứ ba) trên `--home` tạm thời (`2026-12-28 15:09:20.077 +07:00`, `4.274s`, mã thoát `0`, đầu vào kịch bản kiểm thử theo Override 2): đạt `100%`.
- **Tham chiếu bằng chứng:** `docs/final_check.md` (Mục 2, Mục 6, Mục 7).
- **Hạng mục không chạy (`NOT RUN`):** Trích xuất trực tiếp trên mô hình Ollama thật / `eval.b8 --official` — `NOT RUN`.
