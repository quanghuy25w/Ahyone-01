# AHYONE-01 — Báo cáo Hoàn thành Tiểu mốc B7.1 (Nền tảng Hồ sơ SQLite 10 Cột & Kiểm toán 4 Trường)

- **Ngày thực hiện:** `2026-12-26`
- **Tiểu mốc:** `B7.1 — SQLite Foundation`
- **Căn cứ thiết kế:** `D-12` (`Q3 = 3A`, `D-12 §0.3`), `DOCX §11` và `DOCX Phụ lục B.3`.

## 1. Thành phần đã triển khai theo quy trình TDD (`RED → GREEN`)

1. **`agent/memory.py` (Nền tảng SQLite 10 cột):**
   - Khởi tạo bảng `profile` đúng 10 cột chuẩn của `DOCX Phụ lục B.3` (`memory_id`, `subject`, `attribute`, `value`, `evidence`, `source`, `source_trust`, `status`, `created_at`, `updated_at`), kèm ràng buộc toàn vẹn `CHECK` ở tầng SQLite và 2 chỉ mục duy nhất từng phần (`idx_profile_unique_confirmed`, `idx_profile_unique_candidate`).
   - Tự động kiểm tra `PRAGMA quick_check` và đối chiếu `PRAGMA table_info(profile)` khớp chính xác 10 cột mỗi khi mở/truy vấn; từ chối tệp hỏng hoặc sai lược đồ bằng `ProfileDatabaseError`.
   - Bắt buộc tệp cơ sở dữ liệu nằm ngoài kho mã nguồn Git (`resolve_runtime_profile_db_path` → `<AHYONE_HOME>/runtime/profile.sqlite3`, chặn `db_inside_repo`).
   - Kiểm tra nghiêm ngặt 5 thuộc tính cố định (`display_name`, `reply_language`, `reply_style`, `notes_folder`, `note_extension`), chuẩn hóa giá trị, chặn ký tự điều khiển/xuống dòng/thẻ thoát khung, kiểm tra `notes_folder` qua `tools/paths.py` và `note_extension` theo `ALLOWED_FILE_EXTENSIONS`.
   - Kiểm tra nguồn gốc bằng chứng nguyên văn (`evidence in raw_direct_user_turn`, `task_tainted == False`, `source == 'user_turn'`, `source_trust == 'trusted'`).
   - Không có bất kỳ phương thức nào tạo trực tiếp bản ghi `confirmed`; chỉ cho phép `create_candidate`, `confirm_candidate(..., explicit_affirmative=True)`, `reject_candidate`, `get_candidates`, `get_candidate`, `get_confirmed`, `get_confirmed_map` trong giao dịch `BEGIN IMMEDIATE` có `ROLLBACK` an toàn khi khóa DB hoặc lỗi.
2. **`agent/audit.py` (`AuditLogger.log_profile_event`):**
   - Ghi đúng 4 khóa bắt buộc của `D-12 §0.3` (`memory_id`, `attribute`, `event`, `time`); tuyệt đối không lưu giá trị cá nhân, không lưu `evidence`, không lưu mã băm của giá trị hay `evidence`; bảo toàn 100% `log_step` và `log_task_end`.
3. **`tests/test_memory.py` & `tests/test_audit.py`:**
   - Đã kiểm chứng `RED` trước khi viết mã (`ModuleNotFoundError: No module named 'agent.memory'` và `AttributeError: ... 'log_profile_event'`), sửa lỗi thứ tự ưu tiên kiểm tra `invalid_value` trước `invalid_evidence`, và đạt `GREEN` trên toàn bộ các ca kiểm thử lược đồ, ràng buộc SQLite, chuẩn hóa, chuyển trạng thái, trùng lặp, tệp hỏng, khóa DB/rollback và cô lập tệp DB theo từng lượt chạy.

## 2. Kết quả Kiểm thử Toàn bộ

- Lệnh kiểm thử mục tiêu: `.\.venv\Scripts\python.exe -m pytest tests/test_audit.py tests/test_memory.py -v` → **`8 passed in 0.50s`** (mã thoát `0`).
- Lệnh kiểm thử toàn bộ trên Windows: `.\.venv\Scripts\python.exe -m pytest -v` → **`385 passed in 87.40s`** (mã thoát `0`).
