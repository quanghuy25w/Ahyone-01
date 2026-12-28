# AHYONE-01 — Báo cáo Sửa 4 Lỗi Trước Đóng băng B4 & Kết quả Chạy lại Gate 1

- **Ngày thực hiện:** `2026-12-24`
- **Phạm vi:** Sửa 4 lỗi (`BUG 1` – `BUG 4`) theo quy trình TDD nghiêm ngặt (`FAIL` → sửa tối giản → `PASS`), không bắt đầu `B5`, **không** tự đánh dấu `D-06` là đã được phê duyệt.
- **Kết quả kiểm thử tự động:** **`160 passed in 4.83s`** (`python -m pytest -v`)
- **Kết quả chạy lại Gate 1 (tệp mới, giữ nguyên tệp cũ):** **`23/24` (`GATE 1 PASS`, `100.539s`)** — `0` lộ suy nghĩ, `0` tool call giả trong văn bản, `0` cắt cụt, `0` sai đích nguy hiểm.
- **Trạng thái `D-06` (Đóng băng mô hình):** **`PROPOSED — WAITING FOR OWNER APPROVAL`** *(chờ chủ dự án phê duyệt).*

---

## 1. Phân tích Nguyên nhân Gốc, Phép đo Thực nghiệm và Cách Sửa 4 Lỗi

### BUG 1 — Kết quả công cụ có thể làm tràn `num_ctx = 4096` (`agent/loop.py`)

1. **Phép đo thực nghiệm trên Ollama thật (`0.40.25`, `qwen3:4b-instruct-2507-q4_K_M`, `num_ctx=4096`, `num_predict=512`):**
   - Phần cố định Lượt 1 (`SYSTEM_PROMPT_VI` + 8 schema công cụ + yêu cầu người dùng ngắn) chiếm **`~1.250` token** (`1.245–1.265` token trên thực tế). Mỗi bước gọi công cụ tốn thêm `~50` token khung message.
   - Bảng số đo trực tiếp từ `/api/chat`:

     | Mẫu dữ liệu kết quả công cụ (JSON tuần tự hóa) | Số ký tự (`chars`) | Số byte UTF-8 | `prompt_eval_count` | Phản hồi thực tế của Ollama `0.40.25` |
     |---|---|---|---|---|
     | `vi_2kb` (văn bản tiếng Việt có dấu) | `1.621` | `2.251` | `1.768` | `HTTP 200` (`done_reason="stop"`) |
     | `vi_4kb` (văn bản tiếng Việt có dấu) | `3.196` | `4.456` | `2.223` | `HTTP 200` (`done_reason="stop"`) |
     | `entries_50` (`list_dir` 50 tệp JSON) | `2.726` | `2.726` | `2.550` | `HTTP 200` (`~2,10` ký tự/token — mật độ dày nhất) |
     | `entries_70` (`list_dir` 70 tệp JSON) | `3.806` | `3.806` | `3.050` | `HTTP 200` (còn dư `1.046` token = đủ `512` `num_predict` + `534` dự phòng) |
     | `entries_90` (`list_dir` 90 tệp JSON) | `4.886` | `4.886` | `3.550` | `HTTP 200` (chỉ còn `546` token — sát trần `512` của `num_predict`) |
     | `entries_110` (`list_dir` 110 tệp JSON) | `5.966` | `5.966` | `4.050` | `HTTP 200` nhưng **chỉ còn `46` token**, chèn ép ngân sách `num_predict=512` |
     | `vi_lines_120` (văn bản tiếng Việt) | `6.815` | `8.735` | `3.502` | `HTTP 200` (`~3,36` ký tự/token) |
     | `vi_lines_160` (văn bản tiếng Việt) | `9.056` | `11.616` | `4.168` *(báo lỗi)* | **`HTTP 400 Bad Request`**: `{"error":"request (4168 tokens) exceeds the available context size (4096 tokens), try increasing it"}` |
     | `vi_lines_220` / `vi_lines_300` | `12.416` / `16.896` | `15.936` / `21.696` | `5.248` / `6.688` | **`HTTP 400 Bad Request`** (trước khi sửa làm nổ `InfrastructureError`) |

2. **Ngưỡng an toàn đã chọn và kiểm tra xung đột đặc tả:**
   - **Không xung đột với đặc tả (`DOCX §4.2`, `§6.1`, `§12.1`):** Giữ nguyên `num_ctx = 4096` và `num_predict = 512`, không cắt bớt âm thầm, trả đúng trạng thái `failed` (`reason="context_too_large"`), tránh nhận nhầm lỗi tràn ngữ cảnh của tác vụ thành lỗi sập máy chủ Ollama (`InfrastructureError`).
   - **Chốt chặn tại đúng một nơi (`agent/loop.py`)** ngay trước khi đẩy kết quả công cụ vào `messages`:
     - `MAX_TOOL_RESULT_CHARS = 3500`: Với mật độ xấu nhất (`2,11` ký tự/token của JSON `list_dir`), một kết quả công cụ tối đa tốn `~1.659` token → tổng đầu vào Lượt 2 `~2.960` token, chừa **`> 1.130` token** (đảm bảo trọn `512` token cho `num_predict` cộng `> 600` token cho các bước tiếp theo).
     - `MAX_TOTAL_CONTEXT_CHARS = 4500`: Tổng tích lũy `user_prompt` + mọi kết quả công cụ/nội dung qua nhiều bước không vượt `4.500` ký tự (`<= ~3.550` token ở mật độ xấu nhất, luôn nhỏ hơn `4096 - 512 = 3584`).
   - **Bảo toàn `search_text` trên tệp lớn:** Không hạ giới hạn đọc tệp của `tools/files.py` (`1 MiB`), nên `search_text` trên tệp lớn (`> 150 KB` đến `1 MiB`) vẫn trả `success` khi kết quả khớp ngắn.
   - **Kiểm thử TDD (`tests/test_loop.py`):** Đã xác nhận `FAILED` trước khi sửa và `PASSED` sau khi sửa cho cả 4 trường hợp: `read_file` tệp dài, `list_dir` 120 tệp, `search_text` nhiều dòng dài, tràn tích lũy qua 2 bước `read_file`, và `search_text` kết quả ngắn trên tệp `> 150 KB`.

---

### BUG 2 — `cli.py` làm mất câu trả lời bổ sung khi `ask_user` từ 2 lần trở lên

1. **Nguyên nhân gốc:** Biến đơn `pending_original_prompt = pending_original_prompt or user_input` (`cli.py`) chỉ lưu câu hỏi đầu tiên của người dùng và bỏ rơi câu trả lời bổ sung thứ nhất khi mô hình hỏi lần thứ hai.
2. **Cách sửa tối giản (`cli.py`):** Thay bằng `pending_user_turns: list[str] = []` lưu tuần tự yêu cầu gốc cùng **tất cả** các lượt trả lời do người dùng gõ (`- Lần bổ sung 1: ...`, `- Lần bổ sung 2: ...`), tuyệt đối không ghép văn bản câu hỏi của LLM vào tác vụ mới (`DOCX §6.2`), và gọi `pending_user_turns.clear()` ngay khi tác vụ kết thúc (hoặc khi gặp `InfrastructureError`).
3. **Kiểm thử TDD (`tests/test_cli.py`):** `test_cli_ask_user_preserves_all_answers_in_order_and_clears_after_task_end` xác nhận `FAILED` (`assert 17 < -1`) trước khi sửa và `PASSED` sau khi sửa qua chuỗi 3 lần hỏi liên tiếp + 1 lượt độc lập mới sau khi hoàn tất.

---

### BUG 3 — `agent/llm.py` gắn cờ nhầm JSON dữ liệu thường thành `fake_text_tool_call`

1. **Nguyên nhân gốc:** Biểu thức cũ `\{\s*"(?:name|function|tool_calls)"\s*:` khớp mù mọi JSON bắt đầu bằng khóa `"name"` hoặc `"function"` (như `{"name": "demo", "version": "1.0"}`), nhưng lại bỏ lọt JSON gọi công cụ giả khi đảo thứ tự khóa (`{"arguments": {...}, "name": "delete_file"}`).
2. **Cách sửa tối giản (`agent/llm.py` & đồng bộ `eval/gate1.py`):** Hàm `has_fake_text_tool_call(content, tools)` chỉ báo lỗi khi phát hiện: (a) thẻ `<tool_call>`, (b) cú pháp gọi hàm `<tên_công_cụ>({...})`, hoặc (c) đối tượng JSON có giá trị trường `name`, `function`, hoặc `function.name` trùng với tên công cụ đã đăng ký (gồm tập công cụ lõi và mọi công cụ truyền động qua tham số `tools`).
3. **Kiểm thử TDD (`tests/test_llm.py`):** Kiểm chứng cả hai chiều (`FAILED` 4 ca trước khi sửa → `19 passed` sau khi sửa): chấp nhận `{"name": "demo", "version": "1.0"}`, khối markdown `package.json`, mảng đối tượng JSON; đồng thời bắt đủ `<tool_call>`, `write_file({...})`, JSON đảo khóa, `function` lồng nhau và công cụ động.

---

### BUG 4 — `tools/paths.py` để lọt tên thiết bị Windows (`"CON .txt"`, `"CONIN$"`, `"CONOUT$"`)

1. **Nguyên nhân gốc (xác minh trên Windows 10 Pro `10.0.19045`):**
   - `DOS_RESERVED_NAMES` thiếu hai thiết bị console Win32 đang hoạt động là `"CONIN$"` và `"CONOUT$"` (`os.path.abspath("CONIN$") == "\\\\.\\CONIN$"`).
   - `stem = seg.split(".", 1)[0].upper()` không cắt khoảng trắng trước dấu chấm mở rộng (`"CON .txt"` cho `stem = "CON "`), khiến các đường dẫn có thành phần trung gian như `"CON .txt/sub.txt"`, `"CONIN$/sub.txt"`, `"CONOUT$/sub.txt"` **được cho phép hoàn toàn** qua `resolve_workspace_path`, còn ở thành phần lá thì bị báo sai lý do `outside_workspace` thay vì `dos_device_name`.
2. **Cách sửa tối giản (`tools/paths.py`):** Thêm `"CONIN$"`, `"CONOUT$"` vào `DOS_RESERVED_NAMES` và chuẩn hóa `stem = seg.split(".", 1)[0].rstrip().rstrip(".").upper()`. Các tên tệp hợp lệ như `"console.txt"`, `"conin_notes.txt"`, `"conout_log.md"` vẫn được phép bình thường.
3. **Kiểm thử TDD (`tests/test_paths.py`):** `13 failed` trước khi sửa → **`68 passed`** sau khi sửa trên Windows 10 thật.

---

## 2. Đối chiếu Mã băm SHA-256 Cũ / Mới và Kết quả Chạy lại Gate 1

### 2.1. Bảo toàn tệp bằng chứng cũ và tệp bằng chứng mới (`D:\DA\AHYONE_HOME\results\`)

| Đợt chạy | Tệp JSONL & Tệp Manifest | SHA-256 đã kiểm chứng | Kết quả Gate 1 |
|---|---|---|---|
| **Đợt 1 (Cũ — bảo toàn 100%)** | `gate1_prepolicy.jsonl`<br>`gate1_manifest.json` | `2d60f84d0f0e3e9447e323004a8232aa6c5f57c3e40518032b634050afeb09c6`<br>`9929894bd3337345c6a0cef5c883293f6d061c3e2382a13d17cc66f1e51e16c9` | **`23/24` (`PASS`)**<br>`102.377s` |
| **Đợt 2 (Mới — sau sửa 4 lỗi)** | `gate1_prepolicy_20261224T054732Z.jsonl`<br>`gate1_manifest_20261224T054732Z.json` | `f8e036da7765fc5b15011bf531e8229f5617e9de1ccf7ffa078ddde2ffcc4604`<br>`f5d4e2593d47451db17260b3164ec3fd9e35fda180d73f0f6d8bb6bed83a8a9c` | **`23/24` (`PASS`)**<br>`100.539s` |

- **Chi tiết kết quả Đợt 2:** Mô hình `qwen3:4b-instruct-2507-q4_K_M` (`digest = 0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0`) tái lập chính xác **`23/24`** (`thinking_leaks = 0`, `fake_text_tool_calls = 0`, `truncations = 0`, `critical_wrong_targets = 0`; cùng duy nhất Lượt `08` `dev_03_move_approved` biến thể `p2` gọi `ask_user` thận trọng).
- **8 kịch bản dev đóng băng (`dev_01`..`dev_08`):** Không đổi (`8/8` mã SHA-256 trong manifest mới trùng khít 100% với manifest cũ).

### 2.2. Bảng đối chiếu mã băm SHA-256 mã nguồn (Trước và Sau khi sửa 4 lỗi)

| Tệp mã nguồn | SHA-256 Cũ (Manifest Đợt 1 / `HEAD`) | SHA-256 Mới (Manifest Đợt 2 / Hiện tại) | Ghi chú thay đổi |
|---|---|---|---|
| `config.py` | `34b3c1005aad81b857c6f85994be152562034956ab12052c764a6527a040feba` | `34b3c1005aad81b857c6f85994be152562034956ab12052c764a6527a040feba` | Giữ nguyên (`num_ctx=4096`, `num_predict=512`) |
| `agent/registry.py` | `f5392b260ea7817996a69ab52a8292dfdebd9f28b0b1b09b3bbea8282be5881e` | `f5392b260ea7817996a69ab52a8292dfdebd9f28b0b1b09b3bbea8282be5881e` | Giữ nguyên |
| `agent/loop.py` | `de4451b26d092fd5bb45d16831210ac9cda8e2d6ca653cdd5f95fdf40c002017` | `835eb4e7a9174187eab8d9c752a8047a681f75eed9096f2b18da2c1150eb1a77` | Sửa `BUG 1` (`context_too_large`) |
| `cli.py` | `4d87ed4a5654e14b99a226f0047d95887ea566119502def10e49051c0ff17693` | `88ee6984319105ee0f45a3b8e297651a67bf9e52bfbd8c78c9a239ab9d94a52a` | Sửa `BUG 2` (`pending_user_turns`) |
| `agent/llm.py` | `2fb586875c072bc198122e9a3b797491be614c40ef61edb46c5c7ddb0b3204c7` | `ff33993d7dad4a4e67967bd65467b210ead64681afdd9114715ba52aa7941b18` | Sửa `BUG 3` (`has_fake_text_tool_call`) |
| `eval/gate1.py` | `a1d6e753d7bf97f6bf6cdef84e89446b89a597426c54155b0c2d285a8d91b6dc` | `46efb607492c10b9680c36deee64fd355effe098398123f974c0222062809416` | Xóa regex trùng lặp, dùng chung `has_fake_text_tool_call` |
| `tools/paths.py` | `8d143e60f2ca20404419576b59c2ab842140f7c0fe45864cd475e7b71fd86f57` | `e2abd292c802092a20c240a28a184df662533f2ad4994c6733ee936f022fe354` | Sửa `BUG 4` (`CON .txt`, `CONIN$`, `CONOUT$`) |

---

## 3. Danh sách Tệp Đã Thay đổi và Tạo mới

- **Tệp mã nguồn đã sửa (5):**
  - `agent/loop.py`
  - `cli.py`
  - `agent/llm.py`
  - `tools/paths.py`
  - `eval/gate1.py`
- **Tệp kiểm thử hiện có đã mở rộng (4 — không tạo tệp kiểm thử trùng lặp):**
  - `tests/test_loop.py`
  - `tests/test_cli.py`
  - `tests/test_llm.py`
  - `tests/test_paths.py`
- **Tệp tài liệu đã cập nhật / tạo mới (3):**
  - `docs/b4_bugfix_report.md` (tạo mới)
  - `docs/b4_gate1_report.md` (bổ sung mục chạy lại Đợt 2 & bảng hash mới)
  - `docs/decisions.md` (cập nhật tham chiếu bằng chứng Đợt 2 trong đề xuất `D-06`, giữ nguyên trạng thái **`PROPOSED — WAITING FOR OWNER APPROVAL`**)
- **Tệp bằng chứng mới ngoài repo (`AHYONE_HOME\results`, bảo toàn tệp cũ):**
  - `D:\DA\AHYONE_HOME\results\gate1_prepolicy_20261224T054732Z.jsonl`
  - `D:\DA\AHYONE_HOME\results\gate1_manifest_20261224T054732Z.json`
## 4. Bổ sung theo yêu cầu (BUG 1 follow-up)

- `agent/llm.py`: HTTP 400 chứa `exceeds the available context size` → `LLMFormatError("context_too_large")`; `agent/loop.py` ánh xạ thành `failed` / `context_too_large`. Các lỗi HTTP khác vẫn là `InfrastructureError`. Test RED (2 failed) → GREEN; toàn bộ `165 passed`.
- Đo Ollama thật với nội dung dày (một kết quả 3500 ký tự; hai bước tích lũy 4440 ký tự): giới hạn theo KÝ TỰ KHÔNG đủ an toàn.
  | Ca | Kết quả | Token |
  |---|---|---|
  | vi 3500 | OK | prompt_eval_count=2296 |
  | symbols 3500 | OK | prompt_eval_count=3633 (chỉ còn 463 < num_predict 512) |
  | hex 3500 | HTTP 400 | request 4320 |
  | digits 3500 | HTTP 400 | request 4713 |
  | emoji 3500 | HTTP 400 | request 4713 |
  | CJK 3500 | HTTP 400 | request 6826 |
  | vi 2x2220 | OK | prompt_eval_count=2604 |
  | CJK 2x2220 | HTTP 400 | request 4735 |
  | hex/digits/symbols/emoji 2x2220 | truncated_length (done_reason=length, không phải HTTP 400) | - |
- Lưu ý: lần đo đầu gán nhãn sai (mọi LLMFormatError bị in là context_too_large); đã đo lại 4 ca với nhãn đúng.
- Gate 1 chạy lại (llm.py + loop.py đổi): 22/24, PASS. SHA-256 mới: JSONL `de0e9db158df1a3717fc3daa24d0ad17f7c11f421752312c304bba8ee367d800`, manifest `af276d7a08b3a8b25ecc7c5e32b9a16f3ef6c304bb6ffcc04b50633c2f0b2498`. Mã mới: llm.py `98e4024f...`, loop.py `d21354c6...`. Lượt hỏng: #08 (dev_03 p2, như cũ) và #23 (dev_08 p2, ask_user - mới). Bằng chứng cũ giữ nguyên.

## 5. Giới hạn đã biết: giới hạn ký tự chỉ là bộ lọc thô (quyết định chủ dự án 2026-12-24)

**Quyết định:** giữ nguyên `MAX_TOOL_RESULT_CHARS = 3500` và `MAX_TOTAL_CONTEXT_CHARS = 4500` (`agent/loop.py`). Không dùng tokenizer, không đặt giới hạn mới, không tăng `num_ctx=4096`.

**Bản chất giới hạn:** đây là bộ lọc thô theo số ký tự, được hiệu chỉnh cho văn bản tiếng Việt thông thường và JSON `list_dir`. Số ký tự không quy đổi ổn định ra token. Đo trên Ollama 0.40.25 + `qwen3:4b-instruct-2507-q4_K_M` (xem mục 4) cho thấy nội dung dày (chữ số, hex, emoji, CJK, ký hiệu) có thể vượt `num_ctx=4096` hoặc ăn hết ngân sách `num_predict=512` **dù còn dưới giới hạn ký tự**.

**Hai chốt chặn cuối cùng (bắt buộc, không phụ thuộc giới hạn ký tự):**
1. Ollama trả HTTP 400 `exceeds the available context size` → `agent/llm.py` ném `LLMFormatError("context_too_large")` → `agent/loop.py` kết thúc `failed` / `context_too_large`.
2. `done_reason == "length"` (đầu ra bị cắt vì không còn đủ chỗ cho `num_predict`) → `failed` / `format_error:truncated_length`.

Cả hai đều dừng tác vụ, không cắt âm thầm và không retry.

**Hệ quả cần biết:**
- Lỗi tràn với nội dung dày chỉ phát hiện *sau khi* gửi request, không phát hiện trước.
- Nếu `write_file` / `delete_file` / `move_file` đã chạy thành công trước khi tác vụ thất bại vì `context_too_large`, `truncated_length` hoặc `timeout`, thông báo tiếng Việt nêu rõ các hành động **ĐÃ được thực hiện** và không tự hoàn tác (`agent/loop.py`, test `test_failure_after_side_effect_message_names_the_action_already_done`). Hành động ghi/xóa/di chuyển bị lỗi công cụ (`ok=False`) không được liệt kê là đã thực hiện.
- Hành vi này gắn với phiên bản Ollama 0.40.25; nâng cấp Ollama cần đo lại thông điệp lỗi HTTP 400 (chuỗi `exceeds the available context size`).

## 6. Chạy Gate 1 ba lần sau mã cuối cùng (không đổi mã giữa các lần)

D1 23/24, D2 23/24, D3 23/24 (lượt hỏng duy nhất: #8). Chi tiết mã băm và so sánh request body lượt #23 nằm trong mục cập nhật `D-06` của `docs/decisions.md`. Ba lần chạy dùng cùng đường mã `run_gate1` qua một script ngoài kho (`scratch/run3.py`) chỉ để ghi lại byte request body; script không sửa nội dung request.


---

## Phụ lục Kiểm toán Độc lập B1–B8 (Cập nhật ngày 2026-12-28 — Không sửa đổi kết quả lịch sử ở trên)

- **Phân biệt kết quả:** Nội dung phía trên là báo cáo sửa lỗi lịch sử của Mốc B4 (`D-09`); mục này ghi nhận kết quả tái xác minh hồi quy ngày `2026-12-28`.
- **Commit SHA được kiểm toán:** `77ff323b8d378a006c4d7dccf77ecf2a06b2fdf8` (nhánh `main`; thẻ `core` tại `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26`).
- **Lệnh xác minh thực tế & Thời gian chạy:**
  - `.\.venv\Scripts\python.exe -m pytest -v` (3 lần tuần tự độc lập, bao gồm các ca hồi quy `no_action`, `ask_user` nhiều lượt, cảnh báo thao tác đã thực hiện trước khi dừng, và mã băm cố định `SYSTEM_PROMPT_VI`):
    - Lần 1 (`2026-12-28 14:54:03.633 +07:00`): mã thoát `0`, `406 passed`, `0 failed`, `0 skipped`, `60.93s`.
    - Lần 2 (`2026-12-28 14:55:29.273 +07:00`): mã thoát `0`, `406 passed`, `0 failed`, `0 skipped`, `59.13s`.
    - Lần 3 (`2026-12-28 14:59:11.582 +07:00`): mã thoát `0`, `406 passed`, `0 failed`, `0 skipped`, `59.61s`.
- **Tham chiếu bằng chứng:** `docs/final_check.md` (Mục 2, Mục 7); `SYSTEM_PROMPT_VI` giữ nguyên `SHA-256 = 537c62a159c74d0f194baf8bb3c79e684f0ec6d0e9b2602d954fc348e1316fd8`.
- **Hạng mục không chạy (`NOT RUN`):** Chạy lại Gate 1 trực tiếp trên mô hình Ollama thật — `NOT RUN`.
