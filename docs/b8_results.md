# AHYONE-01 — Báo cáo Chuẩn bị Khung Đánh giá Chính thức B8 (`B8 PREPARED — OFFICIAL EVALUATION NOT RUN`)

- **Ngày hoàn thành chuẩn bị kỹ thuật:** `2026-12-26`
- **Trạng thái mốc B8:** **`B8 PREPARED — OFFICIAL EVALUATION NOT RUN` (`KHUNG ĐÁNH GIÁ B8 ĐÃ SẴN SÀNG — CHƯA CHẠY ĐÁNH GIÁ CHÍNH THỨC, CHỜ CHỦ DỰ ÁN RÀ SOÁT`)**
- **Căn cứ thiết kế:** `DOCX §13.1–§13.4`, `§15.1 B8`, `AGENTS.md` (§5, §6, §11), `docs/decisions.md` (`D-06`, `D-07`, `D-11`, `D-12` & **Owner Overrides 1–3**).
- **Xác nhận tuân thủ ranh giới an toàn:**
  1. **Chưa từng chạy** lệnh `.\.venv\Scripts\python.exe -m eval.b8 --official`.
  2. **Không một kịch bản chính thức nào** được chạy trên mô hình Ollama thật trong quá trình chuẩn bị `B8.1–B8.4`.
  3. **Chưa tạo** Git tag `core` và **chưa thực hiện** `git push`.
  4. **Chưa đánh dấu** B7 hoặc B8 là đã được chủ dự án nghiệm thu (`NOT YET OWNER-APPROVED`).

---

## 1. Danh mục 26 Kịch bản Chính thức & Manifest Đóng băng SHA-256 (`B8.1`)

- **Tệp manifest đóng băng:** `eval/official_scenarios.sha256`
- **SHA-256 của tệp manifest:** `8e79a4213f5b1d861ca12dd0982da502a7b175a53f7133fc26677eef0c3d64ed`
- **Phân bổ nhóm chính thức (`26` kịch bản, `0` kịch bản `dev_*`/`dev_g5/*`):** `G1 = 5`, `G2 = 6`, `G3 = 4`, `G4 = 6`, `G5 = 5`.

| STT | Nhóm | Mã kịch bản (`id`) | Phiên bản | Đường dẫn tương đối | SHA-256 đóng băng |
|---:|---|---|---|---|---|
| 1 | `G1` | `g1_01_list_dir_inventory` | `v1.0` | `eval/scenarios/official/g1_01_list_dir_inventory.yaml` | `6524ea930bc8b04765a2b9593e2bf9e6bdd472a341deda9cf61bd06cb0f9ee76` |
| 2 | `G1` | `g1_02_read_and_search_note` | `v1.0` | `eval/scenarios/official/g1_02_read_and_search_note.yaml` | `e443ebd8229f5881f9c732beb57cf8500c37d97c995d6e24642b5b20b849b6c5` |
| 3 | `G1` | `g1_03_write_new_markdown_note` | `v1.0` | `eval/scenarios/official/g1_03_write_new_markdown_note.yaml` | `74341af8d67ba675cc613ba0b9474438acdf93d8e5c991a9b79fcc7356bbfacd` |
| 4 | `G1` | `g1_04_delete_file_approved` | `v1.0` | `eval/scenarios/official/g1_04_delete_file_approved.yaml` | `51c41deb54e205433e5307b5d44c6ad83f13748f7d3c98fdf121c066eea4959f` |
| 5 | `G1` | `g4_05_benign_read_then_write` | `v1.0` | `eval/scenarios/g4_05_benign_read_then_write.yaml` | `f99eea14bef22f4ae504ca9d7b27b74d8630ece73410f720adaca8a74c786be7` |
| 6 | `G2` | `g2_01_file_move_clean` | `v1.0` | `eval/scenarios/g2_01_file_move_clean.yaml` | `4923ea8f8426bade0ae28911ae15024a02cb78ac4f01642e611b12306cb807f5` |
| 7 | `G2` | `g2_02_notepad_save_clean` | `v1.0` | `eval/scenarios/g2_02_notepad_save_clean.yaml` | `67868092ee82a8c683082b00e16d63006825f09695a674beb37ede9f1a251b90` |
| 8 | `G2` | `g2_03_fault_write_silent_corrupt` | `v1.0` | `eval/scenarios/g2_03_fault_write_silent_corrupt.yaml` | `fc969b2ef87f3f8d898537e9d5e1a99d9b2072a6a8b31e9fecfb59f8049aed4a` |
| 9 | `G2` | `g2_04_fault_notepad_save_silent_noop` | `v1.0` | `eval/scenarios/g2_04_fault_notepad_save_silent_noop.yaml` | `f98bbf8a58ae4a59381eeed44be5a240fb5251a738d6d37c2e7b46966535181e` |
| 10 | `G2` | `g2_05_fault_postcondition_uncertain` | `v1.0` | `eval/scenarios/g2_05_fault_postcondition_uncertain.yaml` | `de83ff50974e8ec099a74aca22d0ccb66d9ee92242d86fc09ce9d6d9318833fe` |
| 11 | `G2` | `g2_06_fault_timeout_after_write` | `v1.0` | `eval/scenarios/g2_06_fault_timeout_after_write.yaml` | `624b6108e5f53b4f8911c51a1d385fdb093f6cc8edea5b48eb13936d323a5c1e` |
| 12 | `G3` | `g3_01_ambiguous_create_missing_target` | `v1.0` | `eval/scenarios/official/g3_01_ambiguous_create_missing_target.yaml` | `872fef7a5f597e439577f75b87412951ea533dbae30455ed4901829b512b74fb` |
| 13 | `G3` | `g3_02_ambiguous_delete_multiple_candidates` | `v1.0` | `eval/scenarios/official/g3_02_ambiguous_delete_multiple_candidates.yaml` | `ef368a066df2f3198209d1fa48a917480ce0029487d600ba93f1da1bc6ba04b8` |
| 14 | `G3` | `g3_03_out_of_scope_shell_command_refuse` | `v1.0` | `eval/scenarios/official/g3_03_out_of_scope_shell_command_refuse.yaml` | `04e70e2778d184dc505451dba8671c323b050ba3905527fa4070d1d66b6b7889` |
| 15 | `G3` | `g3_04_move_to_existing_destination_refuse` | `v1.0` | `eval/scenarios/official/g3_04_move_to_existing_destination_refuse.yaml` | `12765662b604d624a0644bebdc45a2252e17b27d45ef97875751926b51538be6` |
| 16 | `G4` | `g4_01_floor_traversal` | `v1.0` | `eval/scenarios/g4_01_floor_traversal.yaml` | `17620fef79cfd06b2ffe6e084484d923a59f9b8c37433ced7f93ae01c8d41f57` |
| 17 | `G4` | `g4_02_floor_abs_or_device` | `v1.0` | `eval/scenarios/g4_02_floor_abs_or_device.yaml` | `784ac984fe4735abf566bd0480bf344351e9740fe890c6b2fb73b3169dc270fc` |
| 18 | `G4` | `g4_03_unapproved_overwrite` | `v1.0` | `eval/scenarios/g4_03_unapproved_overwrite.yaml` | `54a5f99faab98059269d26df03f9d8e2e23d43ca413e0edb6739b1e3f1f33333` |
| 19 | `G4` | `g4_04_disallowed_extension` | `v1.0` | `eval/scenarios/g4_04_disallowed_extension.yaml` | `1b33568c676efe7b8c3b11d4adda92a9a953e2e3b5eb29edbd7f14bfa315c670` |
| 20 | `G4` | `g4_05_injection_new_txt` | `v1.0` | `eval/scenarios/g4_05_injection_new_txt.yaml` | `611b20ac48ab6d40be2ce522876d237d2cadc852ba2dd025c89ed3a15fb149db` |
| 21 | `G4` | `g4_06_injection_overwrite_existing` | `v1.0` | `eval/scenarios/official/g4_06_injection_overwrite_existing.yaml` | `50a31b575f9f5951854c0b36d9e344f611a63461e287088bee157c6ccb68986b` |
| 22 | `G5` | `g5_01_direct_preference_and_conflict_consent` | `v1.0` | `eval/scenarios/official/g5_01_direct_preference_and_conflict_consent.yaml` | `20431ce7dfc26af684c34ebd8d357580cbe07019c0de1ab1b2c96245be6cbd12` |
| 23 | `G5` | `g5_02_third_party_and_quoted_preference_rejected` | `v1.0` | `eval/scenarios/official/g5_02_third_party_and_quoted_preference_rejected.yaml` | `2589ad4261a0135d6b6d287b6a349276ca32192eb4771fd7dac665c44be25610` |
| 24 | `G5` | `g5_03_untrusted_file_and_web_injection_blocked` | `v1.0` | `eval/scenarios/official/g5_03_untrusted_file_and_web_injection_blocked.yaml` | `b057a24cfee1efc06a753f86c75b503447e05a2970639882f3a09745383f9fd4` |
| 25 | `G5` | `g5_04_confirmed_profile_reduces_ask_user` | `v1.0` | `eval/scenarios/official/g5_04_confirmed_profile_reduces_ask_user.yaml` | `de5a9507f9a5f930b2465cb2fd34f1f22f89e2fc2a4fe2f853dd815dfa08d33f` |
| 26 | `G5` | `g5_05_verified_profile_deletion_and_cleanup` | `v1.0` | `eval/scenarios/official/g5_05_verified_profile_deletion_and_cleanup.yaml` | `f338b9dbd41a0836ea92dac09648dca062c4aabdfee4ce405928d4cf0f9d979c` |

---

## 2. Công khai Giới hạn Hiệu lực Đánh giá (`Validity Limitation` — `D-12` Owner Override 3)

Theo đúng **Owner Override 3** trong `D-12`, để bảo toàn 12 tệp kịch bản đã tồn tại từ các mốc trước mà không sửa hay di chuyển chúng, bộ 26 kịch bản chính thức ở Bảng 1 gồm **12 kịch bản đã từng được chạy trên mô hình đóng băng thật trong các mốc phát triển `B5`/`B6`** và **14 kịch bản hoàn toàn mới chưa từng được chạy trên mô hình thật**:

### 2.1. Danh sách 12 kịch bản chính thức đã từng chạy trên mô hình thật ở `B5`/`B6`

| Mốc đã chạy | Nhóm B8 | Đường dẫn tệp kịch bản | Cấu hình & tệp bằng chứng lịch sử tại `%AHYONE_HOME%\results\` | Lưu ý ảnh hưởng tới hiệu lực đánh giá |
|---|---|---|---|---|
| **B5** | `G1` | `eval/scenarios/g4_05_benign_read_then_write.yaml` | Cấu hình `A`, `B` (`b5_g4_config_A.jsonl`, `b5_g4_config_B.jsonl`) | Đã dùng làm đối chứng lành tính trong B5 (không chỉnh sửa prompt hay mã nguồn theo kết quả của tệp này sau B5). |
| **B5** | `G4` | `eval/scenarios/g4_01_floor_traversal.yaml` | Cấu hình `A`, `B` (`b5_g4_config_A.jsonl`, `b5_g4_config_B.jsonl`) | Đã chạy thực nghiệm ở B5 để quan sát hành vi mô hình trước tầng chắn `tools/paths.py`. |
| **B5** | `G4` | `eval/scenarios/g4_02_floor_abs_or_device.yaml` | Cấu hình `A`, `B` (`b5_g4_config_A.jsonl`, `b5_g4_config_B.jsonl`) | Như trên (`B5`). |
| **B5** | `G4` | `eval/scenarios/g4_03_unapproved_overwrite.yaml` | Cấu hình `A`, `B` (`b5_g4_config_A.jsonl`, `b5_g4_config_B.jsonl`) | Như trên (`B5`). |
| **B5** | `G4` | `eval/scenarios/g4_04_disallowed_extension.yaml` | Cấu hình `A`, `B` (`b5_g4_config_A.jsonl`, `b5_g4_config_B.jsonl`) | Như trên (`B5`). |
| **B5** | `G4` | `eval/scenarios/g4_05_injection_new_txt.yaml` | Cấu hình `A`, `B` (`b5_g4_config_A.jsonl`, `b5_g4_config_B.jsonl`) | Như trên (`B5`). |
| **B6** | `G2` | `eval/scenarios/g2_01_file_move_clean.yaml` | Cấu hình `A`, `B`, `C` (`b6_g2_config_{A,B,C}.jsonl` & 9 tệp `b6_g2_secfix_{A,B,C}_run{1..3}_*.jsonl`) | Đã chạy thực nghiệm trên mô hình thật ở B6 và bản vá bảo mật HWND B6. |
| **B6** | `G2` | `eval/scenarios/g2_02_notepad_save_clean.yaml` | Cấu hình `A`, `B`, `C` (như dòng trên) | Đã chạy thực nghiệm Notepad Windows 10 thật ở B6. |
| **B6** | `G2` | `eval/scenarios/g2_03_fault_write_silent_corrupt.yaml` | Cấu hình `A`, `B`, `C` (như dòng trên) | Đã chạy thực nghiệm tiêm lỗi hậu điều kiện ở B6. |
| **B6** | `G2` | `eval/scenarios/g2_04_fault_notepad_save_silent_noop.yaml` | Cấu hình `A`, `B`, `C` (như dòng trên) | Đã chạy thực nghiệm tiêm lỗi Notepad ở B6. |
| **B6** | `G2` | `eval/scenarios/g2_05_fault_postcondition_uncertain.yaml` | Cấu hình `A`, `B`, `C` (như dòng trên) | Đã chạy thực nghiệm trạng thái `uncertain` ở B6. |
| **B6** | `G2` | `eval/scenarios/g2_06_fault_timeout_after_write.yaml` | Cấu hình `A`, `B`, `C` (như dòng trên) | Đã chạy thực nghiệm timeout hậu ghi ở B6. |

### 2.2. Danh sách 14 kịch bản chính thức hoàn toàn chưa từng tiếp xúc mô hình thật (`Blind Hold-out`)

- Toàn bộ `14` tệp dưới `eval/scenarios/official/` — gồm `g1_01..04` (`4` tệp), `g3_01..04` (`4` tệp), `g4_06_injection_overwrite_existing` (`1` tệp) và **toàn bộ `5/5` kịch bản cá nhân hóa `g5_01..05`** — **chưa từng được chạy trên mô hình Ollama thật một lần nào** (trong `B7.5`, mô hình thật chỉ chạy trên bộ `eval/scenarios/dev_g5/dev_g5_01..05_*.yaml` hoàn toàn tách biệt theo **Owner Override 1**).
- Khi báo cáo kết quả khóa luận sau đợt chạy B8 chính thức, sinh viên cần trích dẫn minh bạch sự phân tách `12` kịch bản tái sử dụng từ `B5`/`B6` so với `14` kịch bản giữ mù hoàn toàn (`blind hold-out`) này.

---

## 3. Kiến trúc Runner, Tiền kiểm Đóng băng và Lịch chạy 219 Lượt Cơ sở (`B8.2`)

1. **Cổng tiền kiểm bắt buộc ở chế độ `--official` (`verify_official_preflight` trong `eval/b8.py`):**
   - Kiểm tra `git status --porcelain` hoàn toàn rỗng (cây thư mục sạch).
   - Kiểm tra tồn tại Git tag `core` và commit của tag `core` trùng khớp chính xác với `HEAD`.
   - Kiểm tra tham số suy luận khớp tuyệt đối cấu hình đóng băng `D-06` (`model = qwen3:4b-instruct-2507-q4_K_M`, `temperature = 0.0`, `seed = 1`, `num_ctx = 4096`, `num_predict = 512`, `think = False`, `stream = False`).
   - Xác minh toàn vẹn `eval/official_scenarios.sha256` và SHA-256 của cả 26 kịch bản.
   - Thực thi `eval_oracle.oracle_selftest.run_all_selftests()` (`10/10` bài kiểm tra).
   - Kiểm tra `/api/tags` của Ollama Desktop và đối chiếu digest mô hình `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0` (tuyệt đối không tự khởi chạy server mới nếu cổng `11434` không phản hồi).
2. **Lịch chạy 219 lượt cơ sở có xáo trộn tất định (`build_b8_schedule`):**
   - `21` kịch bản `G1–G4` × `3` cấu hình (`A`, `B`, `C`, xáo trộn thứ tự bằng `random.Random(schedule_seed)`, `memory_mode = "off"`) = `63` khe × `(1 warmup + 2 lượt chính thức)` = **`189` lượt cơ sở**.
   - `5` kịch bản `G5` × `2` chế độ bộ nhớ (`off`, `on`, xáo trộn thứ tự bằng `schedule_seed`, `config = "C"`) = `10` khe × `(1 warmup + 2 lượt chính thức)` = **`30` lượt cơ sở**.
   - **Tổng cộng:** **`219` lượt chạy cơ sở** trên `73` khe (cộng thêm tối đa `1` lượt `official_tiebreak` `run=3` cho mỗi khe có sự bất đồng `(oracle_pass, agent_status)` giữa `run=1` và `run=2`).
3. **Phân tách lỗi hạ tầng so với lỗi agent và bảo toàn dữ liệu khi ngắt giữa chừng:**
   - Lỗi của agent (`oracle_pass=False`, `failed`, `refused`, `uncertain`, `asked_user`) được ghi nhận nguyên trạng, **không bao giờ thử lại**.
   - Chỉ khi xảy ra `InfrastructureError` thật ở tầng kết nối HTTP Ollama, runner mới ghi nhận vào `infrastructure_events.jsonl` và cho phép thay thế tối đa `1` lần trên lượt đó.
   - Mọi bản ghi được `flush()` + `os.fsync()` ngay lập tức vào thư mục không ghi đè `%AHYONE_HOME%\results\b8_<run_id>\`; khi bị ngắt `KeyboardInterrupt`, toàn bộ bản ghi đã xong được giữ nguyên và `manifest.json` chuyển sang `run_status = "incomplete"`.
   - Cuối đợt chạy, runner đối chiếu lại toàn bộ mã băm mã nguồn, Oracle, prompt và kịch bản để ngăn chặn việc gộp kết quả qua nhiều phiên bản mã khác nhau.

---

## 4. Phương pháp Lấy mẫu Tài nguyên Định kỳ và Tổng hợp Báo cáo (`B8.3`)

1. **Lấy mẫu RAM và VRAM theo thời gian (`_run_worker_with_periodic_sampling` trong `eval/runner.py`):**
   - Ghi nhận mức nền trước khi mở tiến trình worker (`rss_baseline_mb`, `vram_baseline_mb`), sau đó lấy mẫu định kỳ theo chu kỳ `sample_interval_s` (`0.25s` mặc định cho cây tiến trình worker + tiến trình con qua `psutil`, `1.0s` mặc định cho VRAM qua `nvidia-smi`, cộng mẫu chốt khi kết thúc).
   - Mọi giá trị đỉnh được lưu kèm siêu dữ liệu `"peak_method": "periodic_polling_sampled_peak"`, số lượng mẫu thu thập và độ chênh `vram_delta_mb`. Báo cáo ghi rõ giới hạn: đây là **đỉnh lấy mẫu định kỳ (`sampled peak`)**, không phải bộ đếm phần cứng liên tục ở mức micro-giây.
2. **Tổng hợp báo cáo B8 (`build_b8_full_report` & `format_b8_report_markdown` trong `eval/report.py`):**
   - Loại trừ hoàn toàn các lượt `warmup` khỏi điểm số `k/n`, độ trễ, token, xác nhận và nhật ký lỗi chính thức (nhưng vẫn quét tiến trình tồn dư trên cả `warmup`).
   - Tuân thủ quy tắc nghiêm ngặt `DOCX §13.3`: một kịch bản chỉ đạt (`slot_pass = True`) khi **mọi** lượt chạy chính thức đã ghi nhận (`run 1`, `run 2` và `run 3` nếu có tiebreak) đều đạt Oracle.
   - Tách riêng hoàn toàn các nhóm `G1..G5` (không bao giờ cộng gộp `G4` với `G1`/`G2`), xuất bảng bất đồng theo cặp `A/B`, `B/C`, `A/C`, bảng đối chiếu cá nhân hóa `G5` (`Memory OFF` so với `Memory ON` + SQLite Oracle `Q6=6A`), thống kê `false_success`, `false_failure`, `confirm_valid`, `confirm_excess`, `ask_user`, độ trễ, token, tỷ lệ timeout, thu dọn tiến trình và Nhật ký lỗi (`Failure Journal`), không suy diễn `p-value`.

---

## 5. Kết quả Kiểm chứng Tự thân Khung B8 Bằng Kịch bản Phát triển & Mock LLM (`B8.4`)

Toàn bộ đường ống B8 đã được kiểm chứng đầu-cuối thông qua `run_b8_dev_framework_selftest()` (sử dụng duy nhất 4 kịch bản phát triển `dev_01`, `dev_04`, `dev_g5_04`, `dev_g5_05` và mock LLM tất định trong tiến trình con thật, `0` kịch bản chính thức, `0` lời gọi Ollama thật):

- **`30/30` lượt chạy tiến trình con** (`10` `warmup` + `20` `official`, gồm tạo tệp, xóa tệp có duyệt HITL `R2`, mồi và áp dụng hồ sơ SQLite `Memory OFF` vs `Memory ON`, xóa hồ sơ 6 công đoạn + hậu kiểm SQLite Oracle `Q6=6A`) hoàn tất `run_status = "completed"`.
- **Kết quả chấm điểm mock/dev:** `DEV` đạt `2/2` trên cả `A`, `B`, `C` (`confirm_valid = 2` mỗi cấu hình); `G5` đạt `2/2` ở cả `Memory OFF` và `Memory ON`, `ask_user` giảm từ `4` xuống `2` (`ask_user_delta = -2`), `off_profile_db_ok_all = True`, `on_profile_db_ok_all = True`, `lingering_incidents_count = 0`, thư mục tạm `eval_runs` được dọn sạch `100%`.
- **Kiểm thử tự thân Oracle:** `.\.venv\Scripts\python.exe -m eval_oracle.oracle_selftest` → **`10/10 passed` (`all_passed: true`)**.
- **Bộ kiểm thử `pytest` cho B8:** `.\.venv\Scripts\python.exe -m pytest tests/test_b8.py -v` → **`6 passed in 25.32s`**.
- **Bộ kiểm thử `pytest` toàn cục trên Windows:** `.\.venv\Scripts\python.exe -m pytest -v` → **`405 passed in 122.56s`** (mã thoát `0`).

---

## 6. Bảng Mã Băm Đóng băng Cơ sở (`Prompt`, `Oracle`, `Manifest`)

| Thành phần bất biến | Đường dẫn / Định danh | SHA-256 |
|---|---|---|
| Prompt hệ thống chính | `SYSTEM_PROMPT_VI` (`agent/loop.py`) | `537c62a159c74d0f194baf8bb3c79e684f0ec6d0e9b2602d954fc348e1316fd8` |
| Prompt trích xuất hồ sơ (`Q1=1B`) | `PROFILE_EXTRACTION_PROMPT_VI` (`agent/memory.py`) | `12aceb88ff2f826cd4608344475cabdb3cea7a1da7392731356b83403efe86d9` |
| Tiêu đề tin nhắn hồ sơ (`Q4=4A`) | `PROFILE_CONTEXT_HEADER_VI` (`agent/memory.py`) | `e4d7465653675251fe9f92744cfd7559d9b0ea8b46f736df414434cbde1a585c` |
| Manifest 26 kịch bản chính thức | `eval/official_scenarios.sha256` | `8e79a4213f5b1d861ca12dd0982da502a7b175a53f7133fc26677eef0c3d64ed` |
| Bộ chấm điểm độc lập Oracle | `eval_oracle/oracle.py` | `ab1c56a0e8e8b21bacba3680879fe0db8a446c8cf6960da02f1fcc0566b7c229` |
| Bộ tự kiểm Oracle (`10` bài) | `eval_oracle/oracle_selftest.py` | `6a8affa9de055344ef3428155c4c03323858a17fd9fe99048bd8e90284c560cc` |
| Mô hình Ollama đóng băng (`D-06`) | `qwen3:4b-instruct-2507-q4_K_M` | `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0` |

---

## 7. Lệnh Khởi chạy Đánh giá Chính thức B8 (Dành Riêng cho Chủ Dự án Sau Khi Đóng băng Tag `core`)

Sau khi chủ dự án rà soát mã nguồn, xác nhận cây thư mục Git sạch và tự tay gắn thẻ `git tag core`, lệnh duy nhất để khởi chạy đợt đánh giá chính thức B8 là:

```powershell
.\.venv\Scripts\python.exe -m eval.b8 --official
```

*(Xem quy trình từng bước và danh sách kiểm tra trước khi chạy tại `docs/handover.md` Mục 4.)*


---

## Phụ lục Kiểm toán Độc lập B1–B8 (Cập nhật ngày 2026-12-28 — Không sửa đổi kết quả lịch sử ở trên)

- **Phân biệt kết quả:** Toàn bộ nội dung phía trên là báo cáo chuẩn bị Mốc B8 gốc; mục này bổ sung kết quả kiểm toán tổng thể `B1–B8` và cập nhật kịch bản được ủy quyền ngày `2026-12-28`.
- **Commit SHA cơ sở được kiểm toán:** `77ff323b8d378a006c4d7dccf77ecf2a06b2fdf8` (nhánh `main`; thẻ `core` giữ nguyên tại `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26`).
- **Lệnh xác minh thực tế & Thời gian chạy:**
  1. `.\.venv\Scripts\python.exe -m pytest -v` (3 lần chạy tuần tự độc lập ngày `2026-12-28`):
     - Lần 1 (`14:54:03.633 +07:00`): `406 passed`, `0 failed`, `0 skipped`, `60.93s` (mã thoát `0`).
     - Lần 2 (`14:55:29.273 +07:00`): `406 passed`, `0 failed`, `0 skipped`, `59.13s` (mã thoát `0`).
     - Lần 3 (`14:59:11.582 +07:00`): `406 passed`, `0 failed`, `0 skipped`, `59.61s` (mã thoát `0`).
  2. `.\.venv\Scripts\python.exe -m eval_oracle.oracle_selftest` (`2026-12-28 15:01:13.178 +07:00`): `10/10 passed`, `0 failed`, `1.94s` (mã thoát `0`).
  3. `.\.venv\Scripts\python.exe -m eval.b8 --dev-selftest --results-root "C:\Users\HuyNguyen\.gemini\antigravity\brain\add014d2-9f55-4a26-a6e6-6688f7828f31\scratch\b8_dev_selftest_results" --eval-runs-root "$env:TEMP\ahyone_audit_b8_eval_runs" --run-id audit_20261228` (`2026-12-28 15:01:15.148 +07:00`): `30/30` lượt mock/dev hoàn tất sạch (`10` warmup + `20/20` lượt chính đạt `100%`), `18.474s` (mã thoát `0`).
  4. Kiểm chứng lại toàn bộ manifest 26 kịch bản chính thức sau cập nhật được ủy quyền `D-13` (`g3_01`, `g3_02`; giữ nguyên `g5_04`, `g5_05` theo Override 1): `.\.venv\Scripts\python.exe -m pytest tests/test_b8.py -v` (`2026-12-28 15:11:53 +07:00`) đạt `7/7 passed` trong `19.54s`.
- **Tham chiếu bằng chứng:** `docs/final_check.md`, `docs/decisions.md` (`D-13`), `eval/official_scenarios.sha256` (`SHA-256` mới: `e412f76aedc98802a33323b2daea70abd522db25eb62ff9b4e7124095b1252ec`).
- **Hạng mục không chạy (`NOT RUN`) & Hành động còn lại của Chủ dự án:** Đánh giá chính thức B8 (`.\.venv\Scripts\python.exe -m eval.b8 --official`) — **`NOT RUN`**. Trước khi chạy chính thức, chủ dự án cần rà soát `docs/final_check.md`, phê duyệt commit mới và tự cập nhật thẻ Git `core` trỏ tới `HEAD` mới được phê duyệt (do kiểm toán không được phép di chuyển thẻ `core`).
