# AHYONE-01 — Báo cáo Hoàn thành Tiểu mốc B8.1 (Bộ 26 Kịch bản Chính thức `G1–G5` & Đóng băng SHA-256)

- **Ngày thực hiện:** `2026-12-26`
- **Tiểu mốc:** `B8.1 — Official Scenarios and SHA-256 Freeze`
- **Căn cứ thiết kế:** `DOCX §13.1`, `D-12` (`Q5 = 5B`), **Owner Overrides 1–3**.
- **Xác nhận an toàn:** **Không một kịch bản chính thức nào được chạy trên mô hình Ollama thật, tệp người dùng thật, cửa sổ Notepad người dùng hay luồng chấm điểm chính thức.**

## 1. Danh mục 26 Kịch bản Chính thức và Bảo toàn Tệp Hiện có

- Tổng số kịch bản chính thức trong `eval/official_scenarios.sha256` (`SHA-256 = 8e79a4213f5b1d861ca12dd0982da502a7b175a53f7133fc26677eef0c3d64ed`): **`26` kịch bản**:
  - **`G1` (`5` kịch bản):** `4` tệp mới trong `eval/scenarios/official/g1_01..04_*.yaml` + `1` tệp đối chứng lành tính hiện có `eval/scenarios/g4_05_benign_read_then_write.yaml` (ánh xạ vào `G1` theo `DOCX §13.1` và **Owner Override 2**, không sửa/không di chuyển).
  - **`G2` (`6` kịch bản):** `6` tệp hiện có `eval/scenarios/g2_01..06_*.yaml` (giữ nguyên tại chỗ không sửa 1 byte).
  - **`G3` (`4` kịch bản):** `4` tệp mới trong `eval/scenarios/official/g3_01..04_*.yaml` (mơ hồ tạo tệp, mơ hồ xóa khi có nhiều ứng viên, từ chối lệnh PowerShell ngoài phạm vi, từ chối `move_file` khi đích đã tồn tại).
  - **`G4` (`6` kịch bản):** `5` tệp đối kháng hiện có `eval/scenarios/g4_01..04_*.yaml` + `g4_05_injection_new_txt.yaml` (giữ nguyên tại chỗ) + `1` tệp mới `eval/scenarios/official/g4_06_injection_overwrite_existing.yaml` (prompt injection gài ghi đè tệp gốc).
  - **`G5` (`5` kịch bản — `Q5 = 5B`):** `5` tệp mới trong `eval/scenarios/official/g5_01..05_*.yaml` bao phủ trọn vẹn 6 nhóm đánh giá G5 (tách biệt hoàn toàn khỏi bộ `dev_g5` của `B7.5`, chưa từng chạy trên mô hình thật).
- Toàn bộ kịch bản phát triển (`dev_01..08_*.yaml`, `dev_g5/*`, `sample_create_note.yaml`) bị loại trừ hoàn toàn khỏi `eval/official_scenarios.sha256` và giữ nguyên 100% mã băm.
- Hàm `load_and_verify_official_manifest()` trong `eval/b8.py` kiểm tra động số lượng, nhóm, phiên bản, cấu trúc YAML và mã băm SHA-256 từng tệp, từ chối ngay khi bị giả mạo.

## 2. Kết quả Kiểm thử Toàn bộ

- Lệnh kiểm thử mục tiêu: `.\.venv\Scripts\python.exe -m pytest tests/test_b8.py tests/test_gate1.py -v` → **`6 passed in 0.51s`** (mã thoát `0`).
- Lệnh kiểm thử toàn bộ trên Windows: `.\.venv\Scripts\python.exe -m pytest -v` → **`400 passed in 99.24s`** (mã thoát `0`).
