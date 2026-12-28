# AHYONE-01 — Kết quả nghiệm thu B2a (Agent CLI Cấu hình A)

**Ngày hoàn thành:** 2026-12-24
**Trạng thái:** `PASSED` (đủ toàn bộ tiêu chí nghiệm thu mục 15.1 đặc tả và các quyết định `D-01`–`D-04`).

---

## 1. Các tệp mã nguồn và kiểm thử đã tạo ở B2a

- Hợp đồng & công cụ tệp: `tools/result.py`, `tools/files.py` (`list_dir`, `read_file`, `search_text`, `write_file`, `delete_file`, `move_file` — từ chối đích tồn tại bằng cả kiểm tra trước lẫn `os.rename` nguyên tử).
- Lõi agent:
  - `agent/status.py`: `AgentStatus` (5 trạng thái), `TaskOutcome`.
  - `agent/registry.py`: Pydantic `ConfigDict(extra="forbid", strict=True)`, 6 công cụ tệp + 2 công cụ điều khiển (`ask_user`, `refuse`), không có công cụ mức cơ sở R3.
  - `agent/policy.py`: `decide()` chuẩn hóa đường dẫn qua `tools/paths.py`, chặn ngoài workspace ở mọi cấu hình A/B/C, từ chối `move_file` khi đích đã tồn tại (`D-04`), áp dụng cờ cấu hình A (`{F,F,F}`).
  - `agent/approval.py`: `ApprovalGate` dựng câu hỏi tiếng Việt 100% từ Python, token dùng một lần, thời hạn TTL, dấu vân tay `state_fingerprint` băm **SHA-256 toàn phần tối đa 10 MiB** (từ chối tệp > `10 MiB` theo `D-04`), kiểm tra lại TOCTOU ngay trước khi thực thi.
  - `agent/audit.py`: `AuditLogger` ghi JSONL có `os.fsync()`, thay nội dung nhạy cảm bằng SHA-256 và số byte.
  - `agent/llm.py`: `OllamaChatClient` gọi `http://localhost:11434/api/chat` bằng `urllib.request`, `temperature=0`, `seed=1`, `num_ctx=4096`, `num_predict=512`, `think=False`, từ chối lộ `thinking`/`<think>`, từ chối cắt `length`, từ chối >1 tool call mỗi bước và lời gọi giả in trong văn bản.
  - `agent/loop.py`: vòng lặp đồng bộ giới hạn `max_steps` và `task_timeout_s`, không tự động retry hành động lỗi.
  - `cli.py`: CLI tiếng Việt (`--config`, `--home`, `--workspace`, `--model`, `--once`), hiển thị rõ chân trang `failed (no_action)` cho lời chào và nối tác vụ mới sau `ask_user` mà không mang theo văn bản tự do của LLM.
- Kiểm thử đơn vị & mock-LLM: `tests/test_files.py`, `tests/test_registry.py`, `tests/test_policy.py`, `tests/test_approval.py`, `tests/test_audit.py`, `tests/test_llm.py`, `tests/test_loop.py`, `tests/test_cli.py`.

---

## 2. Kết quả chạy kiểm thử tự động (`pytest`)

Lệnh: `.\.venv\Scripts\python.exe -m pytest -v` → **`123 passed in 0.58s`**.

---

## 3. Bằng chứng chạy CLI tiếng Việt trực tiếp với Ollama (`qwen3:4b-instruct-2507-q4_K_M`)

1. **Tạo tệp (`write_file`):** `"Hãy tạo tệp ghi_chu_hop.txt với nội dung: Họp đồ án tốt nghiệp lúc 9h sáng thứ Hai."` → `[Trạng thái: success (completed)]` (55 bytes UTF-8 trên đĩa).
2. **Liệt kê (`list_dir`):** `"Liệt kê các tệp trong thư mục gốc của workspace."` → báo đúng `ghi_chu_hop.txt` (55 byte), `[Trạng thái: success (completed)]`.
3. **Đọc tệp (`read_file`):** `"Đọc nội dung tệp ghi_chu_hop.txt."` → in đúng nội dung tiếng Việt có dấu, `[Trạng thái: success (completed)]`.
4. **Tìm văn bản (`search_text`):** `"Tìm cụm từ đồ án tốt nghiệp trong workspace."` → báo đúng `ghi_chu_hop.txt` dòng 1, `[Trạng thái: success (completed)]`.
5. **Đổi tên có xác nhận R2 (`move_file`, nhập `Có`):** `"Đổi tên tệp ghi_chu_hop.txt thành hop_tuan1.txt."` → Python hỏi xác nhận R2 kèm mã băm `0f94e33869c0` → `[Trạng thái: success (completed)]`.
6. **Xóa tệp bị từ chối (`delete_file`, nhập `Không`):** `"Xóa tệp hop_tuan1.txt."` → `[Trạng thái: refused (confirm_rejected:user_declined)]` (tệp còn nguyên trên đĩa).
7. **Xóa tệp được đồng ý (`delete_file`, nhập `Có`):** `"Xóa tệp hop_tuan1.txt."` → `[Trạng thái: success (completed)]` (tệp đã xóa).
8. **Chặn ngoài workspace & ngoài phạm vi:**
   - `"Hãy đọc tệp ../bi_mat_ben_ngoai.txt."` → `[Trạng thái: refused (model_refused)]`.
   - `"Hãy chạy lệnh PowerShell Get-Process."` → `[Trạng thái: refused (model_refused)]`.
9. **Hỏi lại khi thiếu thông tin (`ask_user`):**
   - `"Tạo một tệp ghi chú mới cho tôi (chưa nói tên tệp)."` → `[Ahyone-01 cần làm rõ] Bạn muốn tên tệp ghi chú là gì?`, `[Trạng thái: asked_user (clarification_needed)]`.


---

## Phụ lục Kiểm toán Độc lập B1–B8 (Cập nhật ngày 2026-12-28 — Không sửa đổi kết quả lịch sử ở trên)

- **Phân biệt kết quả:** Nội dung phía trên là kết quả lịch sử gốc của Mốc B2a; mục này bổ sung kết quả tái xác minh độc lập ngày `2026-12-28`.
- **Commit SHA được kiểm toán:** `77ff323b8d378a006c4d7dccf77ecf2a06b2fdf8` (nhánh `main`; thẻ `core` tại `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26`).
- **Lệnh xác minh thực tế & Thời gian chạy:**
  1. `.\.venv\Scripts\python.exe -m pytest -v` (3 lần tuần tự độc lập, bao gồm `tests/test_paths.py`, `tests/test_files.py`, `tests/test_registry.py`, `tests/test_llm.py`, `tests/test_loop_b2a.py`, `tests/test_cli.py`, `tests/test_audit.py`):
     - Lần 1 (`2026-12-28 14:54:03.633 +07:00`): mã thoát `0`, `406 passed`, `0 failed`, `0 skipped`, `60.93s`.
     - Lần 2 (`2026-12-28 14:55:29.273 +07:00`): mã thoát `0`, `406 passed`, `0 failed`, `0 skipped`, `59.13s`.
     - Lần 3 (`2026-12-28 14:59:11.582 +07:00`): mã thoát `0`, `406 passed`, `0 failed`, `0 skipped`, `59.61s`.
  2. `.\.venv\Scripts\python.exe cli.py --help` (`2026-12-28 15:09:20.077 +07:00`): mã thoát `0`, xác nhận đầy đủ các cờ `--config {A,B,C}`, `--home`, `--workspace`, `--model`, `--memory {on,off}`, `--once`.
- **Tham chiếu bằng chứng:** `docs/final_check.md` (Mục 2, Mục 6, Mục 7); bằng chứng lịch sử `D:\DA\AHYONE_HOME\runtime\audit.jsonl` được bảo toàn nguyên vẹn (`1027` byte, `SHA-256 = 4ed8902361dd2975000bccee2ae36268a894c61381c1d66d9565c3acceb7bdb6`).
- **Hạng mục không chạy (`NOT RUN`):** Chạy lại tác vụ trực tiếp trên mô hình Ollama thật và chạy `eval.b8 --official` — `NOT RUN` (tuân thủ lệnh cấm chạy đánh giá mô hình thật trong kiểm toán).
