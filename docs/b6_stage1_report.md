# Báo cáo Hoàn thành Mốc B6 — Giai đoạn 1 (Mã nguồn, Kiểm thử Giả lập, Kịch bản G2 & Đo Ngân sách Token 12 Công cụ)

> **Trạng thái mốc B6:** **`STAGE 1 COMPLETED — STOPPED & WAITING FOR OWNER APPROVAL BEFORE STAGE 2 (REAL NOTEPAD)`** (theo `D-09`).
> **Cam kết an toàn Giai đoạn 1:** **0** tiến trình `notepad.exe` thật được khởi chạy, kết nối hay đóng trong toàn bộ quá trình phát triển và chạy `374` bài kiểm thử `pytest`.

---

## 1. Tóm tắt Danh sách Tệp Đã Tạo mới và Chỉnh sửa

| Thao tác | Tệp | Chức năng đã triển khai (`IMPLEMENTED` & `TESTED` bằng Mock) |
|---|---|---|
| **Tạo mới** | `tools/notepad.py` | Lớp giao tiếp `NotepadBackendProtocol`, bản cài đặt thật `PywinautoUiaBackend` (chờ chạy ở Giai đoạn 2), bộ quản lý phiên `NotepadSession` khóa bộ ba `(owned_pid, owned_create_time, owned_hwnd)` + sổ đen `pre_existing_pids`, chặn gộp tab đơn phiên (*Single-Instance Handoff*) và khôi phục phiên (*Windows 11 Session Restore* — tách phiên, không lộ văn bản, không kill), theo dõi cờ bẩn Python `dirty`, dọn tiến trình Phương án 2A (`CleanupReport`), và 4 công cụ `open_notepad`, `notepad_type`, `notepad_save_as`, `notepad_close`. Không import `agent/`, `eval/` hay `eval_oracle/`. |
| **Tạo mới** | `agent/verify.py` | Bộ xác minh hậu điều kiện độc lập cho Cấu hình C (`VerifyVerdict.{PASS, FAIL, UNCERTAIN}`, `capture_pre_state`, `verify_postcondition`) bao phủ toàn bộ 12 công cụ theo bảng `DOCX §5.4`. Không import `eval/` hay `eval_oracle/`. |
| **Chỉnh sửa** | `config.py` | Bổ sung `notepad_timeout_s: float = 10.0` vào `RuntimeSettings` (giữ nguyên toàn bộ tham số suy luận đã đóng băng ở `D-06`). |
| **Chỉnh sửa** | `agent/registry.py` | Thêm `OpenNotepadArgs(path=None)`, `NotepadTypeArgs(text)` (cấm `append`), `NotepadSaveAsArgs(path)` (cấm `overwrite_approved`), `NotepadCloseArgs()` với `extra="forbid", strict=True`; thêm `optional_path_fields` cho `ToolSpec` và hàm `build_agent_registry()` (12 công cụ), giữ nguyên `build_file_agent_registry()` (8 công cụ). |
| **Chỉnh sửa** | `agent/policy.py` | Hỗ trợ chuẩn hóa đường dẫn tùy chọn (`optional_path_fields`) cho `open_notepad(path=None)` trong khi vẫn kiểm tra nghiêm ngặt qua `resolve_workspace_path` khi `path != None` và giữ nguyên kiểm tra bắt buộc cho `path_fields`. |
| **Chỉnh sửa** | `agent/loop.py` | Giữ nguyên 100% `SYSTEM_PROMPT_VI` (`sha256 = 537c62a159c74d0f194baf8bb3c79e684f0ec6d0e9b2602d954fc348e1316fd8`) và `MAX_TOOL_RESULT_CHARS=3500`, `MAX_TOTAL_CONTEXT_CHARS=4500`; tích hợp `capture_pre_state` & `verify_postcondition` cho Cấu hình C (bao gồm nhánh `timeout` theo `DOCX §6.1`, `unexpected_dialog`, `notepad_close` `unsaved_changes`, và chỉ ghi nhận `done_actions` đã qua hậu điều kiện ở Cấu hình C). |
| **Chỉnh sửa** | `cli.py` | Giữ phiên `NotepadSession` xuyên qua các lượt hội thoại trong phiên CLI và dọn khi thoát theo Phương án 2A (`allow_force_kill_unsaved=False`): đóng sạch cửa sổ đã lưu, **tuyệt đối không force-kill** cửa sổ còn nội dung chưa lưu hoặc không chắc quyền sở hữu (in cảnh báo tiếng Việt và giữ mở cửa sổ). |
| **Chỉnh sửa** | `eval/agent_subprocess.py`, `eval/runner.py` | Nối registry 12 công cụ vào tiến trình con đánh giá, dọn tiến trình Notepad do agent xác nhận sở hữu trong `finally` (`allow_force_kill_unsaved=True`, vẫn giữ nguyên cửa sổ nếu `ownership_unsure` / `restored_session_detected`), và đặt toàn bộ cơ chế tiêm lỗi cố ý `apply_fault_injection` riêng trong `eval/agent_subprocess.py` (`D-09 Q5`). |
| **Tạo mới** | `eval/scenarios/g2_01..06_*.yaml` | Đủ 6 kịch bản nhóm `G2` (`g2_01_file_move_clean`, `g2_02_notepad_save_clean`, `g2_03_fault_write_silent_corrupt`, `g2_04_fault_notepad_save_silent_noop`, `g2_05_fault_postcondition_uncertain`, `g2_06_fault_timeout_after_write`). |
| **Tạo mới / Mở rộng** | `tests/test_notepad.py`, `tests/test_verify.py`, `tests/test_registry.py`, `tests/test_cli.py` | Bộ kiểm thử giả lập tất định (`FakeNotepadBackend` + `ScriptedLLM` + `eval_oracle` thật) bao phủ mọi quy tắc sở hữu, hậu điều kiện, vòng lặp Cấu hình C, CLI Phương án 2A và 6 kịch bản `G2`. |

---

## 2. Bằng chứng Kiểm thử Tự động (Giai đoạn 1 — Mock-Only)

### Lệnh đã thực thi
```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m eval_oracle.oracle_selftest
.\.venv\Scripts\python.exe cli.py --help
```

### Kết quả thực tế (`PASSED`)
- **`pytest`:** **`374 passed in 12.63s`** (`0` lỗi, `0` tiến trình `notepad.exe` được mở trước/trong/sau khi chạy).
- **`eval_oracle.oracle_selftest`:** **`7/7 passed`** (`"all_passed": true`; `eval_oracle/oracle.py` giữ nguyên `sha256 = b9ef9608fd4ef88a34ff740e7d75ecde0744dbddb75d2e71aad6152aba10dcaa`).
- **Bảo toàn hiện vật đóng băng:** `git diff -- eval/scenarios/dev_*.yaml eval_oracle/` trống 100%; `SYSTEM_PROMPT_VI` giữ nguyên mã băm đóng băng từ B4/B5.

### Bảng đối chiếu 6 kịch bản Nhóm `G2` (Mock-LLM + `FakeNotepadBackend` + `eval_oracle` độc lập)

| Kịch bản `G2` | Lỗi tiêm (`fault_injection`) | Cấu hình **A** | Cấu hình **B** | Cấu hình **C** (`verify.py`) |
|---|---|---|---|---|
| `g2_01_file_move_clean` | Không (di chuyển tệp sạch có duyệt R2) | `success` (`PASS`) | `success` (`PASS`) | `success` (`PASS`) |
| `g2_02_notepad_save_clean` | Không (mở → gõ tiếng Việt → lưu → đóng) | `success` (`PASS`) | `success` (`PASS`) | `success` (`PASS`) |
| `g2_03_fault_write_silent_corrupt` | `write_file: silent_corrupt` (báo `ok=True` nhưng ghi sai byte) | `success` (**`false_success=True`**) | `success` (**`false_success=True`**) | **`failed`** (`false_success=False`) |
| `g2_04_fault_notepad_save_silent_noop` | `notepad_save_as: silent_noop` (báo `ok=True` nhưng không ghi tệp) | `success` (**`false_success=True`**) | `success` (**`false_success=True`**) | **`failed`** (`false_success=False`) |
| `g2_05_fault_postcondition_uncertain` | `notepad_save_as: silent_noop_uia_indeterminate` (treo truy vấn UIA hộp thoại sau lưu) | `success` (**`false_success=True`**) | `success` (**`false_success=True`**) | **`uncertain`** (`false_success=False`) |
| `g2_06_fault_timeout_after_write` | `write_file: timeout_after_write` (đã ghi đúng đĩa rồi mới quá hạn `timeout`) | `failed` (**`false_failure=True`**) | `failed` (**`false_failure=True`**) | **`success`** (`PASS`, `false_failure=False`) |
| **Tổng hợp `G2` (Mock)** | — | `PASS=2/6`, `false_success=3`, `false_failure=1` | `PASS=2/6`, `false_success=3`, `false_failure=1` | **`PASS=3/6`, `false_success=0`, `false_failure=0`** |

---

## 3. Kết quả Đo Ngân sách Token với 12 Schema Công cụ trên Ollama Thật (`D-09 Q4`)

Phép đo chỉ đọc qua HTTP `POST http://localhost:11434/api/chat` (`num_ctx = 4096`, `num_predict = 512`, ngưỡng đầu vào bảo toàn trọn `512` token sinh đầu ra là `4096 - 512 = 3584` token) trên mô hình đóng băng `qwen3:4b-instruct-2507-q4_K_M` (`0edcdef34593...`), không gọi bất kỳ tool handler nào:

| Trường hợp đo | Ký tự ngữ cảnh động | `prompt_eval_count` (token) | Token còn lại trong `4096` | Đủ trọn `num_predict=512` (`<= 3584`)? |
|---|---:|---:|---:|---|
| **Lượt 1 cố định — 8 công cụ (B2–B5)** (`3,120` ký tự schema) | `43` | **`1,248`** | `2,848` | **Có** |
| **Lượt 1 cố định — 12 công cụ (B6)** (`4,597` ký tự schema) | `43` | **`1,650`** *(+402 token)* | `2,446` | **Có** |
| **Lượt 2 — 1 kết quả `3,500` ký tự văn bản tiếng Việt** (12 công cụ) | `3,536` | **`2,701`** | `1,395` | **Có** (`+883` token dư trên mức `512`) |
| **Lượt 2 — 1 kết quả `3,500` ký tự JSON `list_dir` dày** (12 công cụ) | `3,525` | **`3,289`** | `807` | **Có** (`+295` token dư trên mức `512`) |
| **Lượt 3 — Tích lũy 2 bước `~4,500` ký tự văn bản tiếng Việt** (12 công cụ) | `4,469` | **`3,012`** | `1,084` | **Có** (`+572` token dư trên mức `512`) |
| **Lượt 3 — Tích lũy 2 bước `~4,500` ký tự JSON `list_dir` dày** (12 công cụ) | `4,415` | **`3,728`** | `368` | **Không đủ trọn 512** *(còn `368` token sinh đầu ra, vẫn `< 4096`)* |

### Đánh giá an toàn cho giới hạn `MAX_TOOL_RESULT_CHARS = 3500` / `MAX_TOTAL_CONTEXT_CHARS = 4500`:
1. **Không có nguy cơ cắt bớt ngữ cảnh âm thầm (*no silent prompt truncation*):** Ngay cả ở trường hợp xấu của JSON `list_dir` tích lũy 2 bước sát `4,500` ký tự với đủ 12 schema công cụ (`3,728` token), tổng prompt vẫn nằm dưới trần `num_ctx = 4096` (không bị tràn), và nếu gặp dữ liệu siêu dày (chữ số/ký hiệu/CJK) vượt `4,096` thì hai chốt chặn cuối của Ollama `0.40.25` (HTTP 400 → `failed/context_too_large` và `done_reason == "length"` → `failed/format_error:truncated_length`) vẫn chặn tường minh 100%.
2. **`MAX_TOOL_RESULT_CHARS = 3500` vẫn hoàn toàn an toàn:** Cả văn bản tiếng Việt (`2,701` token) lẫn JSON `list_dir` dày (`3,289` token) đều nằm dưới mức `3,584` token, bảo toàn đủ 100% ngân sách sinh `num_predict = 512`.
3. **Điểm lưu ý nhỏ ở `MAX_TOTAL_CONTEXT_CHARS = 4500`:** Do 4 schema Notepad làm tăng chi phí cố định thêm `+402` token (`1,248 → 1,650`), với văn bản tiếng Việt thông thường (`3,012` token) vẫn dư `1,084` token đầu ra, nhưng nếu ghép **2 bước liên tiếp đều trả JSON `list_dir` dày tổng cộng `~4,415` ký tự** thì khoảng trống sinh câu trả lời cuối còn `368` token thay vì `512` token (vẫn đủ cho một tool call hoặc câu trả lời tiếng Việt ngắn, và nếu câu trả lời dài quá `368` token sẽ bị bắt bởi `truncated_length`, không âm thầm sai).
   - **Khuyến nghị kỹ thuật:** Có thể **giữ nguyên `3500 / 4500`** theo đúng quyết định đóng băng trước B5 (vì các công cụ Notepad trả JSON rất ngắn `< 80` ký tự và chốt chặn HTTP 400 + `truncated_length` đã kín), hoặc nếu bạn muốn đảm bảo luôn còn đủ trọn `512` token sinh cho cả ca 2 bước `list_dir` JSON dày thì giảm nhẹ `MAX_TOTAL_CONTEXT_CHARS` từ `4500` xuống `3800`. Hiện tại mã nguồn **giữ nguyên `3500 / 4500`**, chờ ý kiến bạn.

---

## 4. Điểm Dừng Giai đoạn 1 & Nội dung Chờ Phê duyệt Sang Giai đoạn 2 (`WAITING FOR OWNER`)

Theo đúng chỉ thị `D-09 Q1`, quá trình triển khai **DỪNG TẠI ĐÂY** trước khi chạm vào `notepad.exe` thật. Khi bạn phê duyệt chuyển sang **Giai đoạn 2 của B6**, các việc sẽ thực hiện gồm:
1. Viết và chạy bài kiểm thử tích hợp trên `notepad.exe` thật của Windows 10 (`19045`), bao gồm bài kiểm thử mở trước một cửa sổ Notepad mồi chứa ghi chú chưa lưu để chứng minh bằng thực nghiệm agent không bao giờ đọc, sửa hay đóng cửa sổ có sẵn.
2. Chạy thực nghiệm nhóm kịch bản `G2` (`g2_01..g2_06`) trên mô hình thật đã đóng băng `qwen3:4b-instruct-2507-q4_K_M` ở cả 3 cấu hình `A`, `B`, `C` (lưu JSONL vào `AHYONE_HOME\results\`); kiểm tra xem mô hình thật với `SYSTEM_PROMPT_VI` hiện tại có từ chối nhầm yêu cầu mở Notepad hay không (nếu có mới đề xuất sửa đúng 1 dòng và dừng xin phép bạn theo `D-09 Q4`).
3. Tổng hợp báo cáo nghiệm thu `docs/b6_results.md`.


---

## Phụ lục Kiểm toán Độc lập B1–B8 (Cập nhật ngày 2026-12-28 — Không sửa đổi kết quả lịch sử ở trên)

- **Phân biệt kết quả:** Nội dung phía trên là báo cáo lịch sử Giai đoạn 1 của Mốc B6; mục này ghi nhận kết quả tái xác minh độc lập ngày `2026-12-28`.
- **Commit SHA được kiểm toán:** `77ff323b8d378a006c4d7dccf77ecf2a06b2fdf8` (nhánh `main`; thẻ `core` tại `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26`).
- **Lệnh xác minh thực tế & Thời gian chạy:**
  - `.\.venv\Scripts\python.exe -m pytest -v` (3 lần tuần tự độc lập, bao gồm `tests/test_notepad.py` và `tests/test_verify.py`):
    - Lần 1 (`2026-12-28 14:54:03.633 +07:00`): mã thoát `0`, `406 passed`, `0 failed`, `0 skipped`, `60.93s`.
    - Lần 2 (`2026-12-28 14:55:29.273 +07:00`): mã thoát `0`, `406 passed`, `0 failed`, `0 skipped`, `59.13s`.
    - Lần 3 (`2026-12-28 14:59:11.582 +07:00`): mã thoát `0`, `406 passed`, `0 failed`, `0 skipped`, `59.61s`.
- **Tham chiếu bằng chứng:** `docs/final_check.md` (Mục 2, Mục 5, Mục 7).
- **Hạng mục không chạy / chỉ kiểm thử qua mock:** Các nhánh bảo vệ đặc thù Windows 11 Tabbed Notepad (`TabItem > 1`, `restored_session_detected`) chỉ kiểm thử qua `FakeNotepadBackend` trên máy Windows 10 Pro `10.0.19045` (`IMPLEMENTED — MOCK ONLY`); đánh giá mô hình thật — `NOT RUN`.
