# AHYONE-01 — Báo cáo Hoàn thành Tiểu mốc B7.0 (Ghi nhận `D-12` & Căn chỉnh Tài liệu Thiết kế B7)

- **Ngày thực hiện:** `2026-12-26`
- **Tiểu mốc:** `B7.0 — Decision and Documentation Alignment`
- **Commit gốc trước khi bắt đầu (`HEAD` ban đầu):** `0ea8dd690f36f9a41c5c54b9f2cb4dfe47984339` (nhánh `main`, cây làm việc sạch `0` thay đổi chưa commit, `0` thẻ Git).

## 1. Công việc đã hoàn thành ở B7.0

1. **Ghi nhận quyết định `D-12 — APPROVED BY OWNER` trong `docs/decisions.md`:**
   - Bảo toàn nguyên vẹn từng byte của `D-01` .. `D-11`.
   - Ghi nhận đầy đủ 6 quyết định kiến trúc: `Q1 = 1B` (trích xuất hồ sơ tách biệt khỏi vòng lặp tác vụ chính, không thêm `propose_profile` vào registry 12 công cụ), `Q2 = 2A` (xác nhận tường minh ngay lập tức, từ chối thì xóa `candidate`, tách rời khỏi `ApprovalGate` R2), `Q3 = 3A` (lược đồ bảng `profile` đúng 10 cột theo `DOCX Phụ lục B.3`), `Q4 = 4A` (chèn hồ sơ `confirmed` qua tin nhắn `system` riêng có giới hạn), `Q5 = 5B` (đúng 5 tệp YAML `G5` chính thức), `Q6 = 6A` (mở rộng `eval_oracle` với `expect.profile_db` bằng `sqlite3` chuẩn).
   - Ghi nhận 3 ràng buộc bảo mật bổ sung: sự kiện kiểm toán hồ sơ trong `audit.jsonl` chỉ lưu đúng 4 khóa `{"memory_id", "attribute", "event", "time"}` (không lưu giá trị, `evidence`, hay mã băm của giá trị/`evidence`); hàm nạp hồ sơ mồi `confirmed` chỉ đặt trong `eval/`; quy trình xóa SQLite 6 công đoạn không dùng ghi đè `0x00` thủ công ở tầng ứng dụng và không khôi phục bản ghi đã xóa.
   - Ghi nhận 3 quy tắc ghi đè (*Owner Overrides*): `B7.5` chạy mô hình thật trên bộ `dev_g5_*.yaml` riêng (5 tệp `g5` chính thức không chạy mô hình thật trước B8); giữ nguyên vị trí các tệp `g2` và `g4` hiện có; công khai giới hạn hiệu lực đối với 12 kịch bản đã chạy ở `B5`/`B6` trong `docs/b8_results.md`.
2. **Căn chỉnh `docs/b7_plan.md` khớp 100% với `D-12`:**
   - Loại bỏ mọi phát biểu mâu thuẫn của bản nháp trước (`propose_profile` trong registry chính, các trường băm trong sự kiện kiểm toán hồ sơ, và nhánh ghi đè `0x00` thủ công khi lỗi xóa).
   - Chốt danh sách 5 thuộc tính cố định (`display_name`, `reply_language`, `reply_style`, `notes_folder`, `note_extension`), lược đồ 10 cột, ranh giới trích xuất/xác nhận/kiểm toán/xóa và bản đồ đầy đủ các tệp nguồn & tệp kiểm thử bị ảnh hưởng.

## 2. Hiện vật đóng băng được bảo toàn (SHA-256 kiểm chứng không đổi)

- `SYSTEM_PROMPT_VI` (`agent/loop.py`): `537c62a159c74d0f194baf8bb3c79e684f0ec6d0e9b2602d954fc348e1316fd8`
- Mô hình đóng băng (`config.py` / `D-06`): `qwen3:4b-instruct-2507-q4_K_M` (`0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0`, `temperature=0.0`, `seed=1`, `num_ctx=4096`, `num_predict=512`, `think=False`, `stream=False`)
- `agent/registry.py`: `5b8493af022935666032be6b16709e399ac04bc5ebf34f0a78318c51e8b0f188`
- `agent/llm.py`: `98e4024f6634c6c2ec2b511256003035f43ddec581da03550fcc61ea73ec293e`
- `eval_oracle/oracle.py` (baseline trước `Q6`): `b9ef9608fd4ef88a34ff740e7d75ecde0744dbddb75d2e71aad6152aba10dcaa`
- Toàn bộ `eval/scenarios/dev_01..08_*.yaml`, `g2_01..06_*.yaml`, `g4_*.yaml`: giữ nguyên 100%.

## 3. Kết quả Kiểm thử Toàn bộ (`pytest` & `oracle_selftest`)

- Lệnh: `.\.venv\Scripts\python.exe -m pytest -v` → **`378 passed in 86.80s`** (mã thoát `0`).
- Lệnh: `.\.venv\Scripts\python.exe -m eval_oracle.oracle_selftest` → **`all_passed: true` (`7/7`)** (mã thoát `0`).


---

## Phụ lục Kiểm toán Độc lập B1–B8 (Cập nhật ngày 2026-12-28 — Không sửa đổi kết quả lịch sử ở trên)

- **Phân biệt kết quả:** Nội dung phía trên là báo cáo lịch sử gốc của Mốc B7.0; mục này bổ sung kết quả tái xác minh ngày `2026-12-28`.
- **Commit SHA được kiểm toán:** `77ff323b8d378a006c4d7dccf77ecf2a06b2fdf8` (nhánh `main`; thẻ `core` tại `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26`).
- **Lệnh xác minh thực tế & Thời gian chạy:**
  - `.\.venv\Scripts\python.exe -m pytest -v` (3 lần tuần tự độc lập ngày `2026-12-28`, `14:54:03`–`15:00:11 +07:00`): cả 3 lần đạt `406 passed`, `0 failed`, `0 skipped` (`60.93s`, `59.13s`, `59.61s`, mã thoát `0`).
  - Xác minh chức năng hồ sơ SQLite thực tế trên `--home` tạm thời độc lập (`2026-12-28 15:09:20.077 +07:00` → `15:09:24.352 +07:00`, `4.274s`, mã thoát `0`): `8/8` nhóm kiểm tra đạt `100%` (xác nhận đầu vào kịch bản kiểm thử theo Override 2; không chạm tới DB thật của chủ dự án).
- **Tham chiếu bằng chứng:** `docs/final_check.md` (Mục 2, Mục 6, Mục 7).
- **Hạng mục không chạy (`NOT RUN`):** Đánh giá mô hình thật / `eval.b8 --official` — `NOT RUN`.
