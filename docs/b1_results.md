# AHYONE-01 — Báo cáo tiến độ B0 & B1 (Durable Checkpoint)

**Ngày cập nhật:** 2026-12-24
**Trạng thái hiện tại:** Đã hoàn tất toàn bộ công việc kỹ thuật của **B0** và **B1**; **DỪNG TRƯỚC B2a** để chờ sinh viên xác nhận **B0 GO/NO-GO**, ngưỡng Gate 0/1 vào `docs/decisions.md` và quyết định các điểm tồn đọng từ Task 02B.

---

## 1. Môi trường và thư viện đã cài (`.venv` + `requirements.txt`)

- `requirements.txt` đã ghim đúng 5 thư viện được duyệt trên Python 3.11.9 (Windows 10 Pro build 19045):
  - `pydantic==2.14.4`
  - `PyYAML==6.0.5`
  - `psutil==7.2.2`
  - `pytest==9.2.0`
  - `pywinauto==0.6.9`

## 2. Tóm tắt bằng chứng B0 (`docs/b0_results.md`)

- **Cổng 0 (`scripts/gate0.py` trên `qwen3:4b-instruct-2507-q4_K_M`, ID `0edcdef34593`):**
  - Lượt 1: `10/10` (`list_dir`, `{'path': 'docs'}`, `20` token/lượt, `20,95–29,90 tokens/s`).
  - Lượt 2: `10/10` (`34` token/lượt, `24,57–28,51 tokens/s`, trả lời tiếng Việt sạch, `thinking_len=0`, `done_reason="stop"`, không `<think>`).
  - Tổng: `10/10` trong `71,66 giây` (`7,72s` nạp lạnh + `2,44–2,62s`/cặp ấm).
  - `ollama ps`: `34%/66% CPU/GPU`, `3.5 GB`, `CONTEXT 4096`; `nvidia-smi`: `NVIDIA GeForce RTX 3050 Ti Laptop GPU` (`595.95`, `3166/4096 MiB` VRAM); RAM trống: `3,27 GB` → `1,84 GB`.
  - Nhật ký: `scripts/gate0_qwen3_4b-instruct-2507-q4_K_M.jsonl`.
  - Phát hiện hạ tầng: `D:\downloads\Ollama\Models` trống; mô hình đang nằm tại `C:\Users\HuyNguyen\.ollama\models`.
- **Notepad UIA & Junction (`scripts/probe_notepad.py`):**
  - `Edit` (`auto_id="15"`), ghi trực tiếp tiếng Việt có dấu qua `iface_value.SetValue` khớp 100%, Save As qua cấu trúc điều khiển (`Edit auto_id="1001"`, `Button auto_id="1"`), tệp lưu mã hóa **`utf-8` (no BOM)** + **`\r\n` (`CRLF`)**, thoát tiến trình sạch.
  - Phát hiện quan trọng: `SetValue` không luôn bật `*` trên tiêu đề dù đóng cửa sổ vẫn bật hộp thoại lưu `['Notepad']` → `tools/notepad.py` ở B5/B6 không được chỉ dựa vào dấu `*`.
  - Junction `mklink /J`: `os.path.realpath` và `Path.resolve()` ra đúng đích; `os.path.islink()` là `False`, nhưng `FILE_ATTRIBUTE_REPARSE_POINT` / `st_reparse_tag` phát hiện chính xác.

## 3. Tóm tắt thành phần B1 đã triển khai và kiểm thử

- `config.py`: cấu hình tối thiểu A/B/C (`CONFIG_PRESETS`), `RuntimeSettings`, `resolve_home_dir()` trỏ ngoài repo.
- `tools/paths.py`: `resolve_workspace_path()` + `PathPolicyError` chặn `..`, cross-drive, UNC (`\\server\...`), `\\?\` / `\\.\`, DOS device (`CON`–`LPT9`), ADS (`:`), dấu chấm/khoảng trắng đầu-cuối, so khớp thành phần không phân biệt hoa thường, và phát hiện reparse point/junction (`FILE_ATTRIBUTE_REPARSE_POINT`).
- `eval_oracle/oracle.py`: oracle độc lập tối thiểu (`sha256_bytes`, `snapshot_directory`, `evaluate_run`), không import `agent/`, `tools/`, `eval/`.
- `eval/runner.py`, `eval/fake_agent.py`, `eval/scenarios/sample_create_note.yaml`, `eval/fixtures/sample_seed.txt`: khung chạy một lần ngoài repo, tệp mồi `canary.txt`, kiểm chứng ca `pass`, `lie_no_write` (`false_success=True`), và `tamper_canary`.
- Bộ kiểm thử: `tests/test_config.py`, `tests/test_paths.py`, `tests/test_oracle_isolation.py`, `tests/test_eval_b1.py`.

## 4. Điều kiện chặn trước khi vào B2a (MANDATORY STOP)

Không tự ý khởi tạo `agent/llm.py` hay chuyển sang B2a cho đến khi sinh viên xác nhận:
1. Ghi ngưỡng đạt Cổng 0/Cổng 1 và quyết định **B0: GO** (cùng phê duyệt nghiệm thu B1) vào `docs/decisions.md`.
2. Phê duyệt thăng cấp hoặc chỉnh sửa `AGENTS.md` và `docs/spec/Ahyone-01_Dac_ta.md` (từ `docs/drafts/*`) cùng các câu hỏi tồn đọng của Task 02B.


---

## Phụ lục Kiểm toán Độc lập B1–B8 (Cập nhật ngày 2026-12-28 — Không sửa đổi kết quả lịch sử ở trên)

- **Phân biệt kết quả:** Toàn bộ nội dung phía trên là kết quả lịch sử gốc của Mốc B1; mục này ghi nhận kết quả tái xác minh độc lập ngày `2026-12-28`.
- **Commit SHA được kiểm toán:** `77ff323b8d378a006c4d7dccf77ecf2a06b2fdf8` (nhánh `main`; thẻ `core` trỏ tới `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26`).
- **Lệnh xác minh thực tế & Thời gian chạy:**
  1. `.\.venv\Scripts\python.exe -m eval_oracle.oracle_selftest`
     - Thời điểm: `2026-12-28 15:01:13.178 +07:00` → `2026-12-28 15:01:15.119 +07:00` (thời lượng `1.94s`, mã thoát `0`).
     - Kết quả: `10 passed` (`7` kiểm tra tệp/canary/tiến trình B1 + `3` kiểm tra SQLite mở rộng ở B7), `0 failed`, `0 skipped`.
  2. `.\.venv\Scripts\python.exe -m pytest -v` (3 lần chạy tuần tự độc lập toàn bộ bộ kiểm thử, bao gồm `tests/test_oracle_isolation.py`, `tests/test_eval_b1.py`, `tests/test_config.py`):
     - Lần 1 (`2026-12-28 14:54:03.633 +07:00` → `14:55:04.943 +07:00`): mã thoát `0`, `406 passed`, `0 failed`, `0 skipped`, thời lượng `60.93s` (`61.310s` wall-clock).
     - Lần 2 (`2026-12-28 14:55:29.273 +07:00` → `14:56:28.726 +07:00`): mã thoát `0`, `406 passed`, `0 failed`, `0 skipped`, thời lượng `59.13s` (`59.453s` wall-clock).
     - Lần 3 (`2026-12-28 14:59:11.582 +07:00` → `15:00:11.518 +07:00`): mã thoát `0`, `406 passed`, `0 failed`, `0 skipped`, thời lượng `59.61s` (`59.935s` wall-clock).
- **Tham chiếu bằng chứng:** `docs/final_check.md` (Mục 2, Mục 3, Mục 7), `tests/test_oracle_isolation.py`, `tests/test_eval_b1.py`.
- **Hạng mục không chạy (`NOT RUN`):** Đánh giá chính thức B8 (`python -m eval.b8 --official`) — `NOT RUN` (bị cấm thực thi trong đợt kiểm toán này).
