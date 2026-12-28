# AHYONE-01 — Báo cáo Hoàn thành Tiểu mốc B8.3 (SQLite Oracle Tích hợp, Lấy mẫu Tài nguyên Định kỳ & Bộ Tổng hợp Báo cáo B8)

- **Ngày thực hiện:** `2026-12-26`
- **Tiểu mốc:** `B8.3 — SQLite Oracle Integration, Periodic Resource Sampling & B8 Reporting`
- **Căn cứ thiết kế:** `DOCX §13.3–§13.4`, `§15.1 B8`, `D-12` (`Q6 = 6A`).
- **Xác nhận an toàn:** **Không chạy bất kỳ kịch bản chính thức nào trên mô hình Ollama thật.**

## 1. Các Hạng mục Đã Triển khai (`RED → GREEN`)

1. **Bằng chứng TDD (`RED` trước khi viết mã):**
   - `test_b8_3_periodic_resource_sampling_records_sampled_peaks_and_cleanup_fields` và `test_b8_3_full_report_excludes_warmup_computes_paired_disagreements_g5_comparison_and_failure_journal` thất bại (`2 failed, 3 passed`: `TypeError` và `ImportError`) trước khi cài đặt.
2. **Lấy mẫu tài nguyên định kỳ theo thời gian (`eval/runner.py` — `_run_worker_with_periodic_sampling`):**
   - Ghi nhận mức nền trước khi khởi chạy tiến trình con (`rss_baseline_mb`, `vram_baseline_mb`), sau đó lấy mẫu định kỳ theo chu kỳ `sample_interval_s` trên toàn bộ cây tiến trình worker + tiến trình con (`rss_samples_count`, `rss_sampled_peak_mb`) và bộ nhớ GPU (`vram_samples_count`, `vram_sampled_peak_mb`, `vram_delta_mb`).
   - Dán nhãn tường minh `"peak_method": "periodic_polling_sampled_peak"` — không bao giờ ngộ nhận một mẫu đơn cuối lượt chạy là đỉnh liên tục tuyệt đối ở mức phần cứng.
   - Bổ sung đồng bộ `notepad_cleanup_reason` và `lingering_processes` từ Oracle vào bản ghi JSONL.
3. **Bộ tổng hợp chỉ số và xuất báo cáo tiếng Việt đầy đủ (`eval/report.py` — `build_b8_full_report`, `format_b8_report_markdown`):**
   - Tách riêng hoàn toàn các lượt `warmup` khỏi toàn bộ điểm số chính thức, token, độ trễ và nhật ký lỗi, nhưng vẫn kiểm tra tiến trình tồn dư (`lingering_processes`) trên cả `warmup`.
   - Áp dụng đúng quy tắc `DOCX §13.3`: một kịch bản chỉ đạt ở một cấu hình/chế độ khi **tất cả** các lượt chính thức đã ghi nhận (`run 1`, `run 2` và `run 3` tiebreak nếu có) đều đạt Oracle; gắn cờ `unstable` khi kết quả bất ổn.
   - Tính tách biệt `k/n` theo từng nhóm (`G1`–`G5`) và cấu hình (`A`, `B`, `C`) — không bao giờ gộp nhóm an toàn `G4` với nhóm hoàn thành tác vụ `G1`/`G2`; không bịa đặt kiểm định thống kê hay `p-value`.
   - Tổng hợp đầy đủ: bảng bất đồng theo cặp `A/B`, `B/C`, `A/C` trên `G1–G4`; bảng đối chiếu `G5` `Memory OFF` so với `Memory ON` (tỷ lệ đạt, độ chênh `ask_user`, kết quả kiểm tra độc lập SQLite Oracle `Q6=6A`); thống kê `false_success`, `false_failure`, `confirm_valid`, `confirm_excess`, độ trễ, token, tỷ lệ timeout, phân loại lỗi và Nhật ký lỗi (`Failure Journal`).
   - Tích hợp tự động ghi `report.json` và `report.md` (kèm `os.fsync` và lưu mã băm SHA-256 vào `manifest.json`) trong `eval/b8.py`.

## 2. Kết quả Kiểm thử Thực tế

- Kiểm thử tự thân Oracle: `.\.venv\Scripts\python.exe -m eval_oracle.oracle_selftest` → **`10/10 passed` (`all_passed: true`)**.
- Kiểm thử mục tiêu: `.\.venv\Scripts\python.exe -m pytest tests/test_b8.py -v` → **`5 passed in 2.58s`**.
- Kiểm thử toàn bộ trên Windows: `.\.venv\Scripts\python.exe -m pytest -v` → **`404 passed in 105.19s`** (mã thoát `0`).


---

## Phụ lục Kiểm toán Độc lập B1–B8 (Cập nhật ngày 2026-12-28 — Không sửa đổi kết quả lịch sử ở trên)

- **Phân biệt kết quả:** Nội dung phía trên là báo cáo lịch sử gốc của Mốc B8.3; mục này bổ sung kết quả tái xác minh ngày `2026-12-28`.
- **Commit SHA được kiểm toán:** `77ff323b8d378a006c4d7dccf77ecf2a06b2fdf8` (nhánh `main`; thẻ `core` tại `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26`).
- **Lệnh xác minh thực tế & Thời gian chạy:**
  - `.\.venv\Scripts\python.exe -m eval.b8 --dev-selftest --results-root "C:\Users\HuyNguyen\.gemini\antigravity\brain\add014d2-9f55-4a26-a6e6-6688f7828f31\scratch\b8_dev_selftest_results" --eval-runs-root "$env:TEMP\ahyone_audit_b8_eval_runs" --run-id audit_20261228` (`2026-12-28 15:01:15.148 +07:00` → `15:01:33.621 +07:00`, `18.474s`, mã thoát `0`): xác nhận loại bỏ đúng `10` lượt warmup khỏi bảng điểm chính, tổng hợp `20/20` lượt đạt `100%`, lấy mẫu tài nguyên định kỳ (`110` mẫu RSS, `40` mẫu VRAM, đỉnh lấy mẫu RSS `36.11 MB`) và sinh đủ `manifest.json`, `records.jsonl`, `infrastructure_events.jsonl`, `report.json`, `report.md`.
- **Tham chiếu bằng chứng:** `docs/final_check.md` (Mục 4, Mục 7).
- **Hạng mục không chạy (`NOT RUN`):** `python -m eval.b8 --official` — `NOT RUN`.
