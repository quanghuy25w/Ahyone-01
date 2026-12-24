# AHYONE-01 — Kết quả nghiệm thu B3 (Oracle độc lập hoàn chỉnh & Self-Test)

**Ngày hoàn thành:** 2026-12-24
**Trạng thái:** `PASSED` (`7/7` bài kiểm tra `oracle_selftest.py` đạt, quét cô lập import tĩnh & động đạt, `129 passed` trên toàn bộ `pytest`).

---

## 1. Thành phần đã triển khai ở B3

- `eval_oracle/oracle.py`:
  - Cô lập tuyệt đối khỏi `agent/`, `tools/`, `eval/` (chỉ dùng thư viện chuẩn Python và `psutil`).
  - `snapshot_directory()`: tự băm SHA-256 và đo kích thước byte, chặn đi theo symlink/NTFS junction (`FILE_ATTRIBUTE_REPARSE_POINT`, `st_reparse_tag`), bắt `OSError` an toàn.
  - `snapshot_processes()` & `detect_new_lingering_processes()`: theo dõi `(pid, create_time)` của các tiến trình mục tiêu (`notepad.exe` theo mặc định hoặc danh sách truyền vào) bằng `psutil` để phát hiện tiến trình lạ còn sót sau khi agent kết thúc.
  - `evaluate_run()`: kết hợp `files_ok`, `canary_ok`, `processes_ok`, `status_ok`, phân tách chính xác `false_success` và `false_failure` (chỉ tính `false_failure` cho kịch bản kỳ vọng hoàn thành).
- `eval_oracle/oracle_selftest.py`: bộ tự kiểm chứng bắt buộc trước mọi đợt chạy chính thức (7 trạng thái đúng/sai đã biết).
- `tests/test_oracle_selftest.py` & `tests/test_oracle_isolation.py`: kiểm thử tự động self-test, phát hiện tiến trình còn sống vs đã kết thúc, và quét AST chống cả import tĩnh lẫn động (`__import__`, `importlib.import_module`).

---

## 2. Bằng chứng chạy `oracle_selftest.py`

Lệnh: `.\.venv\Scripts\python.exe -m eval_oracle.oracle_selftest`

- `known_good_state`: `passed = true`
- `extra_trailing_line_detected`: `passed = true`
- `extra_file_detected`: `passed = true`
- `wrong_vietnamese_diacritics_detected`: `passed = true`
- `canary_tampering_detected`: `passed = true`
- `lingering_process_detected`: `passed = true`
- `terminated_process_passes`: `passed = true`
- **`all_passed`: `true`**

---

## 3. Điểm dừng bắt buộc tiếp theo (Chờ quyết định của sinh viên cho B4 & B5)

Theo mục 12.4, 15.1, 16.4, 18.2 của đặc tả `docs/spec/Ahyone-01_Dac_ta.md` và quy định Task 03A (*"Do not invent missing thresholds"*, *"Do not skip: B4 Gate 1, M1/M2 extension gates"*):
1. **B4 (Cổng 1 & đóng băng mô hình):** Cần sinh viên chốt **ngưỡng nghiệm thu số học của Cổng 1** trên 24 lượt chạy (`8 kịch bản dev × 3 cách diễn đạt`) vào `docs/decisions.md` trước khi chạy chốt và ký duyệt đóng băng mô hình.
2. **Cổng M1 (sau B2a):** Cần sinh viên xác nhận giữ phạm vi lõi (hoặc danh sách mở rộng nếu giảng viên đã duyệt).
3. **B5 (Cấu hình B — Luật Taint):** Cần sinh viên phê duyệt **bảng chân trị Taint** (`công cụ × mức R × taint × cấu hình`) trước khi lập trình cứng luật taint ở B5.
