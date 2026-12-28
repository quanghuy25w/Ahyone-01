# AHYONE-01 — Báo cáo Hoàn thành Tiểu mốc B7.4 (Xóa Hồ sơ 6 Công đoạn Có Kiểm chứng & Tiêm Lỗi Từng Công đoạn)

- **Ngày thực hiện:** `2026-12-26`
- **Tiểu mốc:** `B7.4 — Deletion and Privacy Verification`
- **Căn cứ thiết kế:** `D-12 §0.3` (`Deletion behavior`), `DOCX §11`, `docs/b7_plan.md §2.4`.

## 1. Thành phần đã triển khai theo quy trình TDD (`RED → GREEN`)

1. **Quy trình xóa 6 công đoạn chuẩn tắc trong `agent/memory.py` (`DELETION_STAGES`):**
   - `secure_delete_pragma`: Bật `PRAGMA secure_delete = ON` và truy vấn xác nhận giá trị bật (`>= 1`).
   - `transactional_delete`: Xóa nguyên tử trong giao dịch `BEGIN IMMEDIATE ... COMMIT`.
   - `clear_buffers`: Xóa sạch bộ đệm `_cached_confirmed` trong bộ nhớ tiến trình ứng dụng.
   - `wal_checkpoint`: Chạy `PRAGMA wal_checkpoint(TRUNCATE)` và bắt buộc `busy == 0` (phát hiện ngay nếu có kết nối đọc giữ snapshot WAL).
   - `vacuum`: Chạy `VACUUM` ngoài giao dịch kèm `PRAGMA wal_checkpoint(TRUNCATE)` hậu kiểm và đóng kết nối ghi.
   - `verify`: Kiểm tra không tồn tại tệp phụ `-journal` hoặc tệp phụ lạ, mở kết nối chỉ đọc (`?mode=ro`) kiểm tra `PRAGMA integrity_check == "ok"`, số bản ghi mục tiêu còn lại bằng `0`, `PRAGMA freelist_count == 0`, và kích thước tệp `-wal` (nếu còn tệp rỗng) bằng `0` byte.
2. **Tuân thủ nghiêm ngặt ràng buộc thất bại và giới hạn vật lý của `D-12 §0.3`:**
   - **Không** cài đặt ghi đè `0x00` thủ công ở tầng ứng dụng (*no application-level zero-fill*).
   - **Không** khôi phục âm thầm bản ghi đã xóa khi các bước sau gặp lỗi.
   - Khi bất kỳ công đoạn nào thất bại, trả về `DeletionResult(ok=False, failed_stage=..., error_code=..., diagnostic=...)` và ghi sự kiện `profile_delete_failed` (đúng 4 trường) vào `audit.jsonl`.
   - Giới hạn vật lý trên SSD NVMe (wear-leveling/FTL, `TRIM`), chuỗi bất biến trong RAM CPython, nhật ký NTFS/tệp hoán đổi hệ điều hành và ảnh chụp `VSS`/bản sao lưu được ghi nhận trung thực, không tuyên bố xóa vật lý tuyệt đối.
3. **Kiểm thử TDD (`tests/test_memory.py`):**
   - Xác nhận `RED` (`2 failed`), sau đó đạt `GREEN` trên cả bài kiểm thử quét nhị phân byte thô (`UTF-8` & `UTF-16LE`) cho xóa đơn thuộc tính / xóa toàn bộ hồ sơ lẫn bài kiểm thử tiêm lỗi cho toàn bộ 6 công đoạn (`1..6`, gồm cả khóa ghi độc quyền `BEGIN EXCLUSIVE` và khóa đọc snapshot WAL thật).

## 2. Kết quả Kiểm thử Toàn bộ

- Lệnh kiểm thử mục tiêu: `.\.venv\Scripts\python.exe -m pytest tests/test_memory.py -v` → **`11 passed in 1.08s`** (mã thoát `0`).
- Lệnh kiểm thử toàn bộ trên Windows: `.\.venv\Scripts\python.exe -m pytest -v` → **`394 passed in 85.48s`** (mã thoát `0`).


---

## Phụ lục Kiểm toán Độc lập B1–B8 (Cập nhật ngày 2026-12-28 — Không sửa đổi kết quả lịch sử ở trên)

- **Phân biệt kết quả:** Nội dung phía trên là báo cáo lịch sử gốc của Mốc B7.4; mục này bổ sung kết quả tái xác minh ngày `2026-12-28`.
- **Commit SHA được kiểm toán:** `77ff323b8d378a006c4d7dccf77ecf2a06b2fdf8` (nhánh `main`; thẻ `core` tại `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26`).
- **Lệnh xác minh thực tế & Thời gian chạy:**
  1. `.\.venv\Scripts\python.exe -m eval_oracle.oracle_selftest` (`2026-12-28 15:01:13.178 +07:00` → `15:01:15.119 +07:00`, `1.94s`, mã thoát `0`): `10/10 passed` (bao gồm 3 kiểm tra SQLite `profile_db_valid_confirmed_state`, `profile_db_unauthorized_entry_detected`, `profile_db_deletion_and_vacuum_verified`), `0 failed`, `0 skipped`.
  2. `.\.venv\Scripts\python.exe -m pytest -v` (3 lần tuần tự độc lập ngày `2026-12-28`, `14:54:03`–`15:00:11 +07:00`, bao gồm `tests/test_eval_b7_4.py` và `tests/test_oracle_isolation.py`): cả 3 lần đạt `406 passed`, `0 failed`, `0 skipped` (`60.93s`, `59.13s`, `59.61s`, mã thoát `0`).
- **Tham chiếu bằng chứng:** `docs/final_check.md` (Mục 2, Mục 3, Mục 7).
- **Hạng mục không chạy (`NOT RUN`):** Đánh giá chính thức B8 (`eval.b8 --official`) — `NOT RUN`.
