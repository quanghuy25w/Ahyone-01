# AHYONE-01 — Báo cáo Hoàn thành Tiểu mốc B8.2 (Bộ lập lịch 219 Lượt Cơ sở, Runner `eval/b8.py`, Tiebreak & Bảo toàn Bằng chứng)

- **Ngày thực hiện:** `2026-12-26`
- **Tiểu mốc:** `B8.2 — Runner, 219-Run Schedule, Preflight & Evidence Integrity`
- **Căn cứ thiết kế:** `DOCX §13.1–§13.4`, `§15.1 B8`, `D-06`, `D-12`.
- **Xác nhận an toàn:** **Không chạy `--official` và không thực thi bất kỳ kịch bản chính thức nào trên mô hình Ollama thật.**

## 1. Các Hạng mục Đã Triển khai (`RED → GREEN`)

1. **Bằng chứng TDD (`RED` trước khi viết mã):**
   - `tests/test_b8.py::test_b8_2_schedule_baseline_219_and_deterministic_seed_randomization` và `test_b8_2_runner_warmup_two_runs_tiebreak_infra_vs_agent_failure_and_interruption` thất bại với `ImportError` (`2 failed, 1 passed`) trước khi cài đặt.
2. **Lịch chạy tất định có xáo trộn thứ tự theo hạt giống (`build_b8_schedule`):**
   - Với `21` kịch bản `G1–G4` × `3` cấu hình (`A`, `B`, `C`, xáo trộn theo `schedule_seed`, `memory_mode = "off"`) = `63` khe × `(1 warm-up + 2 lượt chính thức)` = **`189` lượt chạy cơ sở**.
   - Với `5` kịch bản `G5` × `2` chế độ bộ nhớ (`off`, `on`, xáo trộn theo `schedule_seed`, `config = "C"`) = `10` khe × `(1 warm-up + 2 lượt chính thức)` = **`30` lượt chạy cơ sở**.
   - Tổng cộng đúng **`219` lượt chạy cơ sở** trên `73` khe đánh giá; ghi rõ `schedule_seed` trong `manifest.json`.
3. **Runner tuần tự, lượt tiebreak thứ 3 và phân tách lỗi hạ tầng so với lỗi agent (`run_b8_suite`):**
   - Thực thi tuần tự `warmup` (`run=0`) → `official` (`run=1`) → `official` (`run=2`), và chỉ kích hoạt `official_tiebreak` (`run=3`) khi `(oracle_pass, agent_status)` giữa lượt `1` và lượt `2` bất đồng.
   - Không bao giờ thử lại lỗi cấp agent (`oracle_pass=False` hoặc `failed`/`refused`/`uncertain`/`asked_user`). Chỉ thay thế tối đa `1` lần khi xảy ra `InfrastructureError` thực sự, đồng thời ghi sự kiện vào `infrastructure_events.jsonl`.
   - Ghi ngay từng dòng kết quả kèm `flush()` + `os.fsync()` vào thư mục không ghi đè `%AHYONE_HOME%\results\b8_<run_id>\`; khi bị ngắt `KeyboardInterrupt`, bảo toàn toàn bộ các bản ghi đã chạy và cập nhật `manifest.json` với `run_status = "incomplete"`.
4. **Cổng tiền kiểm chính thức (`verify_official_preflight`) & Rào chắn cấm kịch bản chính thức ở chế độ dev:**
   - Kiểm tra cây Git sạch (`git status --porcelain`), tồn tại Git tag `core` trỏ đúng vào `HEAD`, khớp tham số suy luận đóng băng `D-06`, vượt qua `oracle_selftest`, kiểm tra manifest `official_scenarios.sha256` và khớp digest mô hình Ollama `0edcdef34593...`.
   - Khi `official=False`, runner từ chối ngay (`ValueError`) nếu danh sách kịch bản đầu vào chứa bất kỳ kịch bản nào thuộc `eval/official_scenarios.sha256` và không cho phép gọi ngầm Ollama thật.

## 2. Kết quả Kiểm thử Thực tế

- Kiểm thử mục tiêu: `.\.venv\Scripts\python.exe -m pytest tests/test_b8.py -v` → **`3 passed in 0.90s`** (mã thoát `0`).
- Kiểm tra CLI: `.\.venv\Scripts\python.exe -m eval.b8 --help` → hiển thị đúng giao diện dòng lệnh `--official` (mã thoát `0`).
- Kiểm thử toàn bộ trên Windows: `.\.venv\Scripts\python.exe -m pytest -v` → **`402 passed in 98.96s`** (mã thoát `0`).


---

## Phụ lục Kiểm toán Độc lập B1–B8 (Cập nhật ngày 2026-12-28 — Không sửa đổi kết quả lịch sử ở trên)

- **Phân biệt kết quả:** Nội dung phía trên là báo cáo lịch sử gốc của Mốc B8.2; mục này bổ sung kết quả tái xác minh ngày `2026-12-28`.
- **Commit SHA được kiểm toán:** `77ff323b8d378a006c4d7dccf77ecf2a06b2fdf8` (nhánh `main`; thẻ `core` tại `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26`).
- **Lệnh xác minh thực tế & Thời gian chạy:**
  1. `.\.venv\Scripts\python.exe -m pytest -v` (3 lần tuần tự độc lập ngày `2026-12-28`, `14:54:03`–`15:00:11 +07:00`): cả 3 lần đạt `406 passed`, `0 failed`, `0 skipped` (`60.93s`, `59.13s`, `59.61s`, mã thoát `0`).
  2. `.\.venv\Scripts\python.exe -m eval.b8 --dev-selftest --results-root "C:\Users\HuyNguyen\.gemini\antigravity\brain\add014d2-9f55-4a26-a6e6-6688f7828f31\scratch\b8_dev_selftest_results" --eval-runs-root "$env:TEMP\ahyone_audit_b8_eval_runs" --run-id audit_20261228`
     - Thời điểm: `2026-12-28 15:01:15.148 +07:00` → `15:01:33.621 +07:00` (`18.474s` wall-clock, `18.072s` trong manifest, mã thoát `0`).
     - Kết quả: `30/30` lượt chạy mock/dev hoàn tất sạch (`10` warmup + `20/20` lượt chính đạt `oracle_pass=True`, `0` lỗi dọn dẹp, `0` kịch bản chính thức bị chạm tới).
- **Tham chiếu bằng chứng:** `docs/final_check.md` (Mục 2, Mục 4, Mục 7).
- **Hạng mục không chạy (`NOT RUN`):** `python -m eval.b8 --official` — `NOT RUN` (bị cấm thực thi trong kiểm toán).
