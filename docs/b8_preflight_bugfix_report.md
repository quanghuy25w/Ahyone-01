# AHYONE-01 — Báo cáo Chẩn đoán và Khắc phục Lỗi Tiền kiểm B8 (`B8 Preflight Bugfix`)

- **Ngày thực hiện:** `2026-12-26`
- **Phạm vi nhiệm vụ:** Chẩn đoán và sửa lỗi `ValueError: too many values to unpack (expected 2)` trong `verify_official_preflight()` (`eval/b8.py`) theo quy trình TDD nghiêm ngặt (`RED → GREEN`), bảo toàn tuyệt đối Git tag `core` hiện có và không khởi chạy đánh giá B8 chính thức.
- **Xác nhận an toàn:**
  - **Không chạy** `.\.venv\Scripts\python.exe -m eval.b8 --official` và **không gọi** mô hình Ollama thật trên bất kỳ kịch bản chính thức nào.
  - **Không di chuyển, không xóa và không tạo lại** Git tag `core` hiện có.
  - **Không sửa đổi** `D-06`, `D-12`, tham số mô hình/suy luận (`config.py`), `SYSTEM_PROMPT_VI` (`agent/loop.py`), `eval_oracle/*`, `eval/official_scenarios.sha256`, 26 tệp kịch bản chính thức hay bất kỳ bằng chứng đánh giá hiện có nào.

---

## 1. Chẩn đoán Nguyên nhân Gốc (`Root Cause Analysis`)

### 1.1. Lỗi quan sát được khi chạy tiền kiểm chính thức

Tại phiên bản đóng băng `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26` (nơi tag `core` đang trỏ tới), hàm `verify_official_preflight()` trong `eval/b8.py` (dòng `294–297` và dòng `320`) được viết như sau:

```python
selftests = run_all_selftests()
failed_selftests = [name for name, ok in selftests if not ok]
if failed_selftests:
    raise B8PreflightError(f"Oracle self-test thất bại: {failed_selftests}")
...
    "oracle_selftest_count": len(selftests),
```

1. **Bất tương thích cấu trúc dữ liệu trả về:** `verify_official_preflight()` giả định sai rằng `run_all_selftests()` trả về một danh sách các cặp 2 phần tử `(name, ok)`. Thực tế, `run_all_selftests()` trả về một từ điển (`dict[str, Any]`) gồm 2 khóa cấp cao nhất là `"all_passed"` và `"checks"`. Khi Python lặp trực tiếp qua `for name, ok in selftests`, trình lặp duyệt qua các **khóa chuỗi** của từ điển; ngay ở phần tử đầu tiên là chuỗi `"all_passed"` (dài 10 ký tự), phép giải nén `name, ok` nhận 10 giá trị thay vì 2 và ném ngoại lệ:
   `ValueError: too many values to unpack (expected 2)`.
2. **Lỗi tiềm ẩn thứ cấp ở dòng `320`:** Biểu thức `len(selftests)` đếm số lượng khóa của từ điển (`2`) thay vì tổng số bài tự kiểm thực tế trong `selftests["checks"]` (`10`), đồng thời làm mất chi tiết kết quả từng bài tự kiểm trong báo cáo tiền kiểm.
3. **Lý do kiểm thử `B8.2` trước đó chưa bắt được lỗi này:** Trong `tests/test_b8.py` (dòng `311–314`), lời gọi `verify_official_preflight(repo_root=REPO_ROOT, require_core_tag=True)` được chạy khi kho mã chưa có tag `core`, nên hàm luôn dừng sớm ở dòng `263` (`Chưa có Git tag đóng băng 'core'`) trước khi đi tới dòng `294` (`run_all_selftests()`). Khi chủ dự án gắn tag `core` trên cây thư mục sạch, luồng thực thi vượt qua dòng `261–292` lần đầu tiên và bộc lộ lỗi tại dòng `295`.

---

## 2. Cấu trúc Dữ liệu Thực tế của Bộ Tự kiểm Oracle (`Actual Self-Test Result Structure`)

Qua rà soát toàn bộ mã nguồn (`*.py` trên toàn kho lưu trữ), hàm `eval_oracle/oracle_selftest.py::run_all_selftests() -> dict[str, Any]` (dòng `30–203`) là **nguồn sinh kết quả tự kiểm Oracle duy nhất** được gọi bởi `verify_official_preflight()`. Cấu trúc trả về đã được định nghĩa và kiểm chứng tại `tests/test_oracle_selftest.py` (dòng `16–20`) như sau:

```json
{
  "all_passed": true,
  "checks": [
    {"name": "known_good_state", "passed": true},
    {"name": "extra_trailing_line_detected", "passed": true},
    {"name": "extra_file_detected", "passed": true},
    {"name": "wrong_vietnamese_diacritics_detected", "passed": true},
    {"name": "canary_tampering_detected", "passed": true},
    {"name": "lingering_process_detected", "passed": true},
    {"name": "terminated_process_passes", "passed": true},
    {"name": "profile_db_valid_confirmed_state", "passed": true},
    {"name": "profile_db_unauthorized_entry_detected", "passed": true},
    {"name": "profile_db_deletion_and_vacuum_verified", "passed": true}
  ]
}
```

- Cấp gốc là `dict[str, Any]` gồm:
  - `"all_passed"`: `bool` — tổng hợp `all(c["passed"] for c in checks)`.
  - `"checks"`: `list[dict[str, Any]]` — danh sách `10` từ điển (7 bài kiểm tra tệp/tiến trình từ `B3` + 3 bài kiểm tra SQLite Oracle từ `B7.5 Q6=6A`), mỗi phần tử là một `dict` chứa `"name": str`, `"passed": bool` (và có thể mang thêm các trường chẩn đoán mở rộng khi thất bại).

---

## 3. Bằng chứng Quy trình TDD (`RED → Minimal Fix → GREEN`)

### 3.1. Bước `RED` — Viết kiểm thử hồi quy tái hiện chính xác lỗi `ValueError`

Bổ sung hàm kiểm thử `test_b8_preflight_consumes_oracle_selftest_dict_and_preserves_failure_diagnostics` vào `tests/test_b8.py` (dựng kho Git tạm thời sạch có đủ 26 tệp kịch bản đóng băng + manifest + tag `core` hợp lệ, gọi `run_all_selftests()` thật, đồng thời kiểm thử các nhánh bài tự kiểm thất bại có trường chẩn đoán chi tiết và cấu trúc bất thường) và tách kiểm thử thiếu tag `core` ở `test_b8_2` sang một kho Git tạm không có tag `core`.

Kết quả chạy trước khi sửa `eval/b8.py`:

```text
Command: .\.venv\Scripts\python.exe -m pytest tests/test_b8.py -k "preflight_consumes_oracle_selftest" -v
Exit code: 1

tests/test_b8.py:809: in test_b8_preflight_consumes_oracle_selftest_dict_and_preserves_failure_diagnostics
    preflight_report = verify_official_preflight(...)
eval/b8.py:295: in verify_official_preflight
    failed_selftests = [name for name, ok in selftests if not ok]
E   ValueError: too many values to unpack (expected 2)
======================= 1 failed, 6 deselected in 4.94s =======================
```

### 3.2. Bản sửa tối giản (`Minimal Fix` trong `eval/b8.py`)

1. Mở rộng `B8PreflightError` giữ thêm thuộc tính có cấu trúc `self.details: dict[str, Any]` mà không làm thay đổi hành vi chuỗi ngoại lệ hiện có.
2. Cài đặt hàm `_consume_oracle_selftest_result(raw_result: Any) -> dict[str, Any]`:
   - Xác thực chặt chẽ `raw_result` là `dict`, có `"all_passed"` kiểu `bool`, `"checks"` là `list` không rỗng, và từng phần tử trong `"checks"` là `dict` có `"name"` (`str` không rỗng) cùng `"passed"` (`bool` tường minh — không ép kiểu truthy lỏng lẻo). Nếu sai cấu trúc, đóng an toàn bằng `B8PreflightError`.
   - Bảo toàn nguyên vẹn toàn bộ các trường chẩn đoán bổ sung ở cả cấp mục kiểm tra (`reason`, `freelist_count`, ...) và cấp gốc (`diagnostic`, ...).
   - Khi có bất kỳ mục nào `passed is not True` hoặc `all_passed is not True`, ném `B8PreflightError` kèm chuỗi JSON đầy đủ của các mục lỗi và đính kèm `details={"oracle_selftest": report, "failed_checks": failed_checks}`.
   - Khi đạt `100%`, trả về báo cáo chuẩn hóa cho `verify_official_preflight()` (`"oracle_selftest_count": 10` và `"oracle_selftest": report`), đồng thời lưu `"oracle_selftest"` vào `manifest.json` của đợt chạy B8 chính thức.

### 3.3. Bước `GREEN` — Xác nhận kiểm thử hồi quy đạt

```text
Command: .\.venv\Scripts\python.exe -m pytest tests/test_b8.py -k "preflight_consumes_oracle_selftest" -v
Exit code: 0

tests/test_b8.py::test_b8_preflight_consumes_oracle_selftest_dict_and_preserves_failure_diagnostics PASSED [100%]
======================= 1 passed, 6 deselected in 4.62s =======================
```

---

## 4. Kết quả Kiểm thử Hồi quy Toàn diện trên Windows

| Hạng mục kiểm thử | Lệnh thực thi | Kết quả thực tế |
|---|---|---|
| **Tự kiểm Oracle độc lập (`B3` + `B7 Q6`)** | `.\.venv\Scripts\python.exe -m eval_oracle.oracle_selftest` | **`10/10 passed` (`"all_passed": true`)**, mã thoát `0` |
| **Kiểm thử tiền kiểm B8, khung B8 dev/mock (`30` lượt tiến trình con) & cô lập Oracle** | `.\.venv\Scripts\python.exe -m pytest tests/test_b8.py tests/test_oracle_selftest.py tests/test_oracle_isolation.py -v` | **`14 passed in 50.51s`**, mã thoát `0` |
| **Toàn bộ bộ kiểm thử Windows (`pytest` toàn cục)** | `.\.venv\Scripts\python.exe -m pytest -v` | **`406 passed in 128.08s (0:02:08)`**, mã thoát `0` |

---

## 5. Danh sách Tệp Đã Sửa đổi / Tạo mới & Bảo toàn Hiện vật Đóng băng

| Thao tác | Đường dẫn tệp | Mô tả phạm vi |
|---|---|---|
| **Chỉnh sửa** | `eval/b8.py` | Bổ sung `B8PreflightError.details`, `_consume_oracle_selftest_result()` và ghi nhận đầy đủ `oracle_selftest` vào kết quả tiền kiểm + `manifest.json` (`SHA-256` mới: `4733c4ed6ab2e22850c4faaf79af5025dbfc1a6c679e909fbce3f67a72957bd9`). |
| **Chỉnh sửa** | `tests/test_b8.py` | Thêm kiểm thử hồi quy `test_b8_preflight_consumes_oracle_selftest_dict_and_preserves_failure_diagnostics` và cô lập kho Git tạm không có tag `core` trong `test_b8_2`. |
| **Tạo mới** | `docs/b8_preflight_bugfix_report.md` | Báo cáo kỹ thuật tiếng Việt cho bản sửa lỗi tiền kiểm B8. |
| **Bảo toàn 100% (`0` byte thay đổi)** | `config.py`, `cli.py`, `agent/*`, `tools/*`, `eval_oracle/*`, `docs/decisions.md` (`D-06`, `D-12`), `eval/official_scenarios.sha256` và toàn bộ 26 tệp kịch bản chính thức, cùng mọi tệp bằng chứng trong `D:\DA\AHYONE_HOME\results\` | Không thay đổi bất kỳ byte nào. |

*(Lưu ý bảo vệ cây làm việc của chủ dự án: Trong quá trình kiểm tra `git status --short`, phát hiện tệp `requirements.txt` có thay đổi bên ngoài chưa stage — được nối thêm 12 gói phụ thuộc bắc cầu vốn đã nằm trong `requirements-lock.txt`. Tuân thủ quy tắc bảo vệ công việc hiện có của người dùng, tệp `requirements.txt` được giữ nguyên vẹn trên đĩa và không đưa vào commit bản vá này.)*

---

## 6. Trạng thái Git Tag `core` Hiện tại & Đánh giá Yêu cầu Đóng băng Lại (`Core Re-Freeze Assessment`)

### 6.1. Thông tin Git tag `core` hiện có (được giữ nguyên 100%)

- **Tên tag:** `core` (annotated tag)
- **SHA đối tượng tag (`refs/tags/core`):** `7060e92d7b12e6e1b8a53926ef17c95afcb8b34a`
- **SHA commit đích mà `core` đang trỏ tới (`refs/tags/core^{commit}`):** `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26` (*"B8.4: verify B8 dev/mock framework end-to-end and add Vietnamese B8 report and handover"*)
- **Trạng thái bảo vệ:** Tag `core` **không bị xóa, không bị di chuyển và không bị tạo lại**.

### 6.2. Bản sửa lỗi này có yêu cầu đóng băng lại tag `core` hay không?

**Kết luận: CÓ — BẮT BUỘC cần chủ dự án phê duyệt và cập nhật lại tag đóng băng `core` sang commit mới trước khi chạy `--official`**, vì hai lý do kỹ thuật trực tiếp:

1. **Ràng buộc đối chiếu `HEAD == refs/tags/core^{commit}` trong `verify_official_preflight()` (`eval/b8.py`):**
   Cổng tiền kiểm chính thức bắt buộc commit `HEAD` đang chạy phải trùng khớp 100% với commit của tag `core`. Sau khi commit bản vá lỗi này, `HEAD` tiến lên commit mới còn tag `core` cũ vẫn trỏ vào `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26` (nơi vẫn còn lỗi `ValueError`). Nếu không cập nhật tag `core` sang commit mới, `verify_official_preflight()` sẽ từ chối khởi chạy vì lệch SHA giữa `HEAD` và `core`; ngược lại nếu `git checkout core` về `555cd018...`, lỗi `ValueError` cũ sẽ tái xuất hiện.
2. **Tính nhất quán của bảng băm `source_hashes` trong `manifest.json`:**
   Hàm `collect_code_and_prompt_hashes()` ghi nhận SHA-256 của toàn bộ `eval/*.py` (bao gồm `eval/b8.py`) vào `manifest.json` của đợt đánh giá chính thức. Dù toàn bộ mã nguồn runtime của Agent (`config.py`, `cli.py`, `agent/*`, `tools/*`), bộ chấm điểm `eval_oracle/*`, các prompt đóng băng và 26 kịch bản chính thức **hoàn toàn không đổi**, việc cập nhật lại tag `core` vào commit bản vá mới là cần thiết để tag `core` phản ánh đúng chính xác mã băm `eval/b8.py` được dùng trong đợt chạy B8 chính thức.

### 6.3. Các bước dành cho Chủ Dự án (chỉ thực hiện khi Chủ Dự án quyết định chạy B8 chính thức)

1. Kiểm tra và xử lý thay đổi chưa stage trong `requirements.txt` (theo `AGENTS.md §10`, `requirements.txt` chỉ giữ 5 thư viện trực tiếp và bản chụp đầy đủ nằm ở `requirements-lock.txt`) để đảm bảo `git status --short` hoàn toàn rỗng.
2. Sau khi rà soát commit bản vá này và xác nhận cây Git sạch, cập nhật tag `core` có chủ đích lên `HEAD` mới rồi mới chạy lệnh đánh giá chính thức `.\.venv\Scripts\python.exe -m eval.b8 --official`.


---

## Phụ lục Kiểm toán Độc lập B1–B8 (Cập nhật ngày 2026-12-28 — Không sửa đổi kết quả lịch sử ở trên)

- **Phân biệt kết quả:** Nội dung phía trên là báo cáo sửa lỗi preflight lịch sử (`ee46bb9`); mục này ghi nhận kết quả tái xác minh hồi quy ngày `2026-12-28`.
- **Commit SHA được kiểm toán:** `77ff323b8d378a006c4d7dccf77ecf2a06b2fdf8` (nhánh `main`; thẻ `core` tại `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26`).
- **Lệnh xác minh thực tế & Thời gian chạy:**
  1. `.\.venv\Scripts\python.exe -m eval_oracle.oracle_selftest` (`2026-12-28 15:01:13.178 +07:00`, `1.94s`, mã thoát `0`): `10/10 passed`, `0 failed`.
  2. `.\.venv\Scripts\python.exe -m pytest tests/test_b8.py -v` (`2026-12-28 15:11:53 +07:00`, `19.54s`, mã thoát `0`): `7/7 passed` (bao gồm `test_b8_preflight_consumes_oracle_selftest_dict_and_preserves_failure_diagnostics`).
- **Tham chiếu bằng chứng:** `docs/final_check.md` (Mục 3, Mục 4, Mục 7).
- **Hạng mục không chạy (`NOT RUN`):** `python -m eval.b8 --official` — `NOT RUN`.
