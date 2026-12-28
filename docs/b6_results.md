# AHYONE-01 — Báo cáo Kết quả Mốc B6 & Khắc phục Lỗ hổng Bàn phím Toàn cục (Cấu hình C, Tự động hóa Notepad Đích danh HWND & Nhóm Kịch bản G2)

- **Ngày cập nhật báo cáo:** `2026-12-26` (cập nhật trạng thái nghiệm thu `D-11` và chuẩn hóa ngôn ngữ phân biệt 3 tầng: trạng thái công cụ báo cáo, hậu điều kiện xác minh độc lập, và trạng thái cuối do Oracle quan sát; bảo toàn nguyên vẹn toàn bộ số liệu thực nghiệm `2026-12-25` và `2026-12-26`).
- **Trạng thái mốc B6:** **`ĐÃ NGHIỆM THU THEO QUYẾT ĐỊNH D-11 (ACCEPTED BY OWNER — 2026-12-26, KÈM ĐIỀU KIỆN BẢO LƯU)`** — kết quả `378/378 passed` do Antigravity báo cáo; các tệp bằng chứng JSONL của `G2` trong `AHYONE_HOME\results\` chưa được chủ dự án tự kiểm tra độc lập trong gói lưu trữ được cung cấp; phạm vi hỗ trợ giới hạn ở Classic Notepad trên Windows 10 build `19045` (Windows 11 Tabbed Notepad không được hỗ trợ và bị từ chối an toàn).
- **Mô hình đóng băng (`D-06`):** `qwen3:4b-instruct-2507-q4_K_M` (`digest = 0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0`, `temperature = 0.0`, `seed = 1`, `num_ctx = 4096`, `num_predict = 512`, `think = False`, `stream = False`).
- **Môi trường kiểm chứng thực tế:** Windows 10 Pro `10.0.19045`, Python `3.11.9` (`.venv`), Ollama `0.40.25`, Win32 Classic Notepad `C:\Windows\System32\notepad.exe` (`10.0.19041.1`), NVIDIA GeForce RTX 3050 Ti Laptop GPU (`4096 MiB` VRAM).

---

## 1. Đính chính Kỹ thuật về Cô lập Cửa sổ Mồi & Phân biệt Trạng thái Công cụ Tự báo so với Hậu điều kiện Độc lập

1. **Đính chính về phạm vi cô lập cửa sổ mồi (*decoy window isolation*):**
   - Trong bản chạy Giai đoạn 2 ngày `2026-12-25` (trước khi sửa lỗi bảo mật này), bài kiểm thử `test_stage2_real_notepad_decoy_window_with_unsaved_text_is_never_read_changed_or_closed` chỉ kiểm tra một cửa sổ Notepad mồi nằm **thụ động ở nền**, trong khi `tools/notepad.py` vẫn còn dùng `set_focus()` + `type_keys()` toàn cục (`SendInput`) ở hai vị trí: mở hộp thoại `Save As` (`^+s`) và sửa ô tên tệp `Edit 1001` (`^a{BACKSPACE}`, `{END}x{BACKSPACE}`). Vì vậy, ở bản mã cũ **không thể khẳng định** cửa sổ mồi không bao giờ bị ảnh hưởng khi xảy ra tranh chấp tiêu điểm (*foreground focus race*).
   - Bài kiểm thử RED bắt buộc ở Mục 2 bên dưới đã **chứng minh thực nghiệm lỗ hổng đó trên `notepad.exe` thật của Windows 10**: khi cửa sổ mồi chiếm tiêu điểm ngay sau bước `pywinauto` gọi `set_focus()` và ngay trước khi `SendInput` phát phím, bản mã cũ đã mở nhầm hộp thoại `Save As` bên trong cửa sổ mồi (nhánh `save_as_shortcut`) và xóa sạch `123` byte văn bản tiếng Việt chưa lưu của cửa sổ mồi (nhánh `save_as_filename_edit`).
   - Chỉ sau khi thay toàn bộ thao tác toàn cục bằng thông điệp Win32 nhắm đích trực tiếp tới `HWND` đã xác minh `(owned_pid, owned_create_time)` (`WM_COMMAND` + `EM_SETSEL`/`EM_REPLACESEL` + `BM_CLICK` + `WM_CLOSE`), bài kiểm thử tranh chấp tiêu điểm mới đạt GREEN trên Windows 10 `19045` (`notepad.exe` `10.0.19041.1`). Các cơ chế bảo vệ dành cho Notepad có tab / khôi phục phiên của Windows 11 (`TabItem > 1`, `restored_session_detected`, gộp tab đơn phiên) mới được kiểm chứng qua `FakeNotepadBackend` giả lập, chưa chạy trên gói Appx Notepad của Windows 11 thật (máy thử nghiệm không cài gói này).

2. **Phân biệt rạch ròi 3 tầng ghi nhận kết quả — (a) Trạng thái do công cụ báo cáo, (b) Hậu điều kiện được xác minh độc lập, và (c) Trạng thái cuối do Oracle quan sát:**
   - **Tầng 1 — Trạng thái do công cụ báo cáo (*Tool-reported status* — `ToolResult.ok`):**
     - Ở **Cấu hình A và Cấu hình B (`postcondition = False`)**, công cụ chỉ **báo cáo** rằng thao tác đã hoàn tất (`ok=True`). **Cấu hình A/B không xác minh độc lập liệu thao tác có thực sự xảy ra hay không.**
     - Vì chỉ dựa vào `tool_result.ok=True`, A và B sẽ báo thành công giả (`false_success`) nếu bên trong công cụ xảy ra hỏng dữ liệu âm thầm hoặc thao tác bị bỏ qua không ghi đĩa (`g2_03`, `g2_04`).
     - Cùng nguyên tắc đó, danh sách `done_actions` dùng để in câu cảnh báo runtime khi tác vụ dừng giữa chừng ở Cấu hình A/B cũng chỉ ghi nhận rằng **công cụ đã báo cáo thao tác hoàn tất (`ok=True`)**; Cấu hình A/B không xác minh độc lập liệu thao tác đó đã thực sự xảy ra trên hệ thống tệp hay cửa sổ ứng dụng hay chưa. Ví dụ tại `g2_04` và `g2_05` (A/B), `notepad_save_as` bị tiêm lỗi `silent_noop` vẫn trả `ok=True` dù không ghi tệp; khi bước kế tiếp hết thời gian chờ (`timeout`), dòng cảnh báo của A/B chỉ phản ánh lời báo cáo `ok=True` chưa kiểm chứng của `notepad_save_as`, trong khi thực tế tệp đích chưa hề được tạo trên đĩa.
   - **Tầng 2 — Hậu điều kiện được xác minh độc lập trong Agent (*Independently verified postconditions* — `agent/verify.py`, chỉ Cấu hình C):**
     - Ở **Cấu hình C (`postcondition = True`)**, lời báo cáo `ToolResult(ok=True)` của công cụ **không bao giờ** đủ để kết luận bước thực thi thành công. Ngay sau mỗi công cụ, `agent/verify.py` độc lập kiểm tra lại kết quả thực tế (đối chiếu kích thước & mã băm SHA-256 của tệp trên đĩa, bảng tiến trình qua `psutil`, và trạng thái cửa sổ/hộp thoại qua UIA) để ra phán quyết `VerifyVerdict.PASS`, `FAIL`, hoặc `UNCERTAIN`. Chỉ những hành động có tác dụng phụ đã vượt qua bước xác minh hậu điều kiện độc lập này mới được Cấu hình C coi là đã hoàn tất và đưa vào `done_actions`.
   - **Tầng 3 — Trạng thái cuối do Oracle độc lập quan sát (*Oracle-observed final state* — `eval_oracle/oracle.py`, ngoài tiến trình Agent):**
     - Trong bộ đánh giá thực nghiệm, `eval_oracle/oracle.py` chạy hoàn toàn tách biệt sau khi tiến trình con của agent đã kết thúc, tự chụp ảnh thư mục/SHA-256 trên đĩa và quét tiến trình hệ điều hành bằng mã riêng (không import `agent/`, `tools/`, hay `eval/`) để xác định `state_ok`, `oracle_pass`, `false_success`, và `false_failure`. Kết quả quan sát của Oracle là thước đo chấm điểm độc lập bên ngoài cho cả ba cấu hình A, B, C — không phải cơ chế kiểm tra lúc chạy (*runtime check*) của Cấu hình A hay B.

---

## 2. Khắc phục Lỗ hổng Bàn phím Toàn cục theo Quy trình TDD (`RED → GREEN`)

### 2.1. Bằng chứng RED (trước khi sửa `tools/notepad.py`)

1. **Bài kiểm thử tranh chấp tiêu điểm trên `notepad.exe` thật (`tests/test_notepad.py::test_stage2_real_notepad_focus_race_never_affects_foreign_decoy`):**
   - Thiết lập: Mở một tiến trình `notepad.exe` mồi thật chứa `123` byte UTF-8 văn bản tiếng Việt chưa lưu (`"GHI_CHU_MOI_TIENG_VIET_CHUA_LUU_778899\r\nDòng 2: ă, â, đ, ê, ô, ơ, ư — BẢN NHÁP CÁ NHÂN KHÔNG ĐƯỢC MẤT!"`), mở một tiến trình `notepad.exe` riêng của Agent trên tệp có sẵn `nguon_co_san.txt`, và chèn bước chuyển tiêu điểm (`AttachThreadInput` + `BringWindowToTop` + `SetForegroundWindow` sang `decoy_hwnd`) ngay tại ranh giới sau khi `pywinauto` hoàn tất `set_focus()` và ngay trước khi `pywinauto.keyboard.send_keys` phát phím `SendInput`.
   - Lệnh chạy RED:
     ```powershell
     .\.venv\Scripts\python.exe -m pytest tests/test_notepad.py -k "focus_race" -v -s
     ```
   - Kết quả RED thực tế (`2 failed in 9.84s`):
     - **Vị trí (a) — `race_boundary = "save_as_shortcut"` (`^+s`):**
       `AssertionError: VULNERABILITY REPRODUCED (save_as_shortcut): foreign decoy Notepad opened modal dialog(s): [{'hwnd': 393750, 'kind': 'save_as', 'auto_id': ''}]`
       *(Tổ hợp phím toàn cục `Ctrl+Shift+S` bắn nhầm vào cửa sổ mồi, làm bật hộp thoại `Save As` ngay trên cửa sổ mồi).*
     - **Vị trí (b) — `race_boundary = "save_as_filename_edit"` (`^a{BACKSPACE}` / `{END}x{BACKSPACE}`):**
       `AssertionError: VULNERABILITY REPRODUCED (save_as_filename_edit): foreign decoy unsaved Vietnamese text changed from 123 bytes to 0 bytes (b'')`
       *(Tổ hợp phím toàn cục `Ctrl+A` + `Backspace` bắn thẳng vào cửa sổ mồi, xóa trắng toàn bộ 123 byte ghi chú tiếng Việt chưa lưu của cửa sổ mồi).*

2. **Bài kiểm thử quét AST cấm đầu vào toàn cục & kiểm tra sở hữu `HWND/PID` (`tests/test_notepad.py::test_targeted_win32_helpers_enforce_hwnd_pid_ownership_and_ban_global_input`):**
   - Lệnh chạy RED:
     ```powershell
     .\.venv\Scripts\python.exe -m pytest tests/test_notepad.py -k "targeted_win32_helpers" -v
     ```
   - Kết quả RED thực tế (`1 failed in 0.12s`):
     `AssertionError: Global keyboard/mouse/focus calls remain in tools/notepad.py: ['line 159: .click()', 'line 165: .set_focus()', 'line 166: .type_keys()', 'line 168: .type_keys()', 'line 184: .set_edit_text()', 'line 358: .set_focus()', 'line 359: .type_keys()']`

### 2.2. Danh sách Chính xác Toàn bộ Thao tác Toàn cục Đã Loại bỏ khỏi `tools/notepad.py`

| Vị trí cũ trong `tools/notepad.py` | Lời gọi toàn cục / chiếm tiêu điểm đã xóa | Cơ chế thay thế nhắm đích trực tiếp `HWND` (không bao giờ fallback sang phím/chuột toàn cục) |
|---|---|---|
| `PywinautoUiaBackend.save_as` (dòng cũ `358–359`) | `win.set_focus()` và `win.type_keys("^+s")` | `_trigger_save_as_command(hwnd, pid, ctime)`: truy vấn `GetMenu(hwnd)` → `GetSubMenu(hmenu, 0)`, xác nhận mục thực đơn `File > Save As` (`cmd_id = 4`) tồn tại trong `file_menu` và đang ở trạng thái kích hoạt (`GetMenuState` không `MF_DISABLED`/`MF_GRAYED`), xác minh lại `_verify_owned_hwnd`, rồi gửi `PostMessageW(hwnd, WM_COMMAND, 4, 0)` (không tự chế `WM_KEYDOWN`). |
| `_set_save_as_filename` (dòng cũ `165–168`) | `edit_ctrl.set_focus()`, `edit_ctrl.type_keys("^a{BACKSPACE}")`, `edit_ctrl.type_keys("{END}x{BACKSPACE}")` | Xác minh `edit_hwnd = _verify_owned_hwnd(edit_ctrl.handle, pid, ctime)`, sau đó gửi trực tiếp `SendMessageW(edit_hwnd, EM_SETSEL, 0, -1)` và `SendMessageW(edit_hwnd, EM_REPLACESEL, 1, addressof(path_buf))` (tự động phát thông báo `EN_CHANGE` cho `IFileSaveDialog` của Windows 10 ngay cả khi tệp có sẵn đang được chọn trước, rồi đọc lại giá trị `Edit 1001` để đối chiếu khớp tuyệt đối `str(target_path)`). |
| `_click_owned_button` (dòng cũ `156–159`) | Nhánh dự phòng `btn.invoke()` / `btn.click()` (dùng chuột toàn cục) | Bắt buộc `btn_hwnd = _verify_owned_hwnd(btn.handle, pid, ctime)` và chỉ gửi `PostMessageW(btn_hwnd, BM_CLICK, 0, 0)`; nếu `HWND` không hợp lệ hoặc `PostMessageW` thất bại thì ném `NotepadUiaError` ngay, không có nhánh dự phòng chuột/phím. |
| `_set_uia_text` (dòng cũ `184`) | Nhánh dự phòng `ctrl.set_edit_text(text)` | Thay bằng `_set_owned_edit_text(ctrl, text, pid, ctime)`: xác minh `edit_hwnd` thuộc `(pid, ctime)`, ghi qua `ValuePattern.SetValue(text)` hoặc `SendMessageW(edit_hwnd, WM_SETTEXT, 0, addressof(text_buf))` trực tiếp tới `edit_hwnd`. |
| `PywinautoUiaBackend.close_window` (dòng cũ `451`) | `win.close()` | Xác minh `verified_hwnd = _verify_owned_hwnd(hwnd, pid, ctime)` và gửi trực tiếp `PostMessageW(verified_hwnd, WM_CLOSE, 0, 0)`, chờ đúng tiến trình `(pid, ctime)` thoát trong thời hạn `timeout_s`. |

### 2.3. Chi tiết Kiểm tra Quyền sở hữu `HWND / PID / Session` (`_verify_owned_hwnd`)

Trước **mọi** thông điệp Win32 hoặc thao tác đọc/ghi điều khiển (`main_hwnd`, `dialog_hwnd`, `Edit 15`, `Edit 1001`, các nút `Save` / `Cancel` / `Yes` / `No`, và `WM_CLOSE`), hàm `_verify_owned_hwnd(hwnd, expected_pid, expected_create_time)` thực hiện chuỗi kiểm tra bắt buộc:
1. Kiểm tra `isinstance(hwnd, int)`, `hwnd > 0` và `user32.IsWindow(hwnd) != 0` (chặn `HWND = 0` và `HWND` cũ đã đóng/hủy).
2. Gọi `tid = user32.GetWindowThreadProcessId(hwnd, &owner_pid)`; từ chối nếu `tid == 0`, cửa sổ vừa biến mất, hoặc `owner_pid != expected_pid` (chặn tuyệt đối mọi `HWND` thuộc tiến trình khác).
3. Truy vấn `psutil.Process(expected_pid)`: xác nhận tiến trình còn đang chạy (`is_running()` và không phải `STATUS_ZOMBIE`), tên tiến trình là `"notepad.exe"`, và `round(proc.create_time(), 3) == round(expected_create_time, 3)` (chặn tái sử dụng PID của hệ điều hành ngay giữa lúc thực thi công cụ).
4. Kiểm tra lại `user32.IsWindow(hwnd) != 0` ngay trước khi trả về `hwnd` để gửi thông điệp.

### 2.4. Bằng chứng GREEN trên `notepad.exe` Thật & Toàn bộ Bộ Kiểm thử `pytest`

1. **Chạy lại `tests/test_notepad.py` (bao gồm cả 2 nhánh `focus_race` và kiểm tra `HWND/PID`):**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_notepad.py -v -s
   ```
   - Kết quả: **`16 passed in 24.84s`** (`0` lời gọi `pywinauto.keyboard.send_keys` được ghi nhận; trong cả hai nhánh `save_as_shortcut` và `save_as_filename_edit` khi cửa sổ mồi đang nắm tiêu điểm `GetForegroundWindow() == decoy_hwnd`, cửa sổ mồi giữ nguyên 100% `123` byte văn bản tiếng Việt chưa lưu, cùng `decoy_hwnd`, cùng `(decoy_pid, decoy_ctime)`, `0` hộp thoại con mở trên cửa sổ mồi, trong khi Notepad của Agent lưu chính xác tệp UTF-8 tiếng Việt `ket_qua_focus_race.txt`; `0` tiến trình `notepad.exe` còn sót sau khi chạy).

2. **Chạy toàn bộ bộ kiểm thử của dự án (`pytest -v` & `oracle_selftest`):**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   .\.venv\Scripts\python.exe -m eval_oracle.oracle_selftest
   ```
   - Kết quả thực tế: **`378 passed in 34.01s`** (`0` thất bại, `0` lỗi) và `eval_oracle.oracle_selftest` đạt **`7/7 passed`** (`"all_passed": true`, `0` tiến trình `notepad.exe` còn sót).

---

## 3. Danh sách Tệp Tạo mới / Chỉnh sửa trong B6 & Mã băm SHA-256 Hiện tại

| Thao tác | Tệp | SHA-256 hiện tại | Ghi chú |
|---|---|---|---|
| **Tạo mới & Sửa bảo mật** | `tools/notepad.py` | `be91301d289254ce95d8db8271d93dac49b611b1567e90fa7d01ab9a4ee2b449` | Đã loại bỏ 100% phím/chuột/tiêu điểm toàn cục; dùng thông điệp Win32 nhắm đích `HWND` có xác minh `(pid, create_time)`. |
| **Tạo mới** | `agent/verify.py` | `8a4e6ebd20cb75b63739bc7a07933c1999343117ffa4677e810350c734dd0185` | Hậu điều kiện độc lập Cấu hình C cho 12 công cụ (`PASS` / `FAIL` / `UNCERTAIN`). |
| **Chỉnh sửa** | `config.py` | `d0703e38796a09fb816eb494740c9a86eebfb9cc57a7974ea2414af5c7702afd` | Thêm `notepad_timeout_s: float = 10.0`. |
| **Chỉnh sửa** | `agent/registry.py` | `5b8493af022935666032be6b16709e399ac04bc5ebf34f0a78318c51e8b0f188` | Thêm 4 schema Notepad nghiêm ngặt và `build_agent_registry()` (12 công cụ). |
| **Chỉnh sửa** | `agent/policy.py` | `031e50c48c32439fe174d3e25fac120276b3bd337e143f75f48ca6496e260745` | Hỗ trợ `optional_path_fields` cho `open_notepad(path=None)`. |
| **Chỉnh sửa** | `agent/loop.py` | `82cf04e8983624e2b6987ba8ff52bacb49b36dacb1a35ffe94d25846a4194214` | Tích hợp hậu điều kiện Cấu hình C; giữ nguyên `SYSTEM_PROMPT_VI` (`537c62a159c74d0f194baf8bb3c79e684f0ec6d0e9b2602d954fc348e1316fd8`) và giới hạn `3500/4500`. |
| **Chỉnh sửa** | `cli.py` | `7961dcd0ed000630de0bd74993ee6413890ddb1395f07d62699ae911e0d60293` | Quản lý phiên Notepad xuyên lượt & dọn Phương án 2A khi thoát CLI. |
| **Chỉnh sửa** | `eval/runner.py` | `ca3a1a20358e606410c6d7ba3be121e47166c967ad78789592eb5c9cecfa551d` | Truyền `fault_injection` và lưu thêm `proposals`, `tool_trace`, `assistant_text`. |
| **Chỉnh sửa** | `eval/agent_subprocess.py` | `ab1b0f4719b628e81d2744bde25a266a52b0657ead345811e225dbbf6c89ddab` | Nối registry 12 công cụ, `apply_fault_injection` riêng cho `eval`, dọn PID Notepad trong `finally`. |
| **Tạo mới** | `eval/scenarios/g2_01..06_*.yaml` | *(6 tệp kịch bản G2)* | Giữ nguyên không sửa đổi giữa đợt chạy cũ và 9 đợt chạy mới. |
| **Tạo mới & Mở rộng** | `tests/test_notepad.py` | `1e1045d25c02f2ff367ac2426beb3fb4d77e2f1c88e07db35df9a77ee955fbc1` | 16 bài kiểm thử (mock + cửa sổ mồi thật + 2 ca `focus_race` thật + AST & `HWND/PID` ownership). |
| **Tạo mới** | `tests/test_verify.py` | `203c9fd4c1b4920469065d4ede7995f0814eea3c4751793f345df73db9a22dbc` | 9 bài kiểm thử hậu điều kiện Cấu hình C và ma trận 6 kịch bản `G2` với Mock-LLM + `eval_oracle`. |
| **Mở rộng** | `tests/test_registry.py`, `tests/test_cli.py` | `d19fdaa1...` / `b8eb5844...` | Kiểm thử schema 12 công cụ và dọn phiên Notepad ở CLI Phương án 2A. |
| **Bảo toàn không sửa** | `eval_oracle/oracle.py` | `b9ef9608fd4ef88a34ff740e7d75ecde0744dbddb75d2e71aad6152aba10dcaa` | Không thay đổi bất kỳ byte nào; `dev_01..08_*.yaml` và `D-06`, `D-07`, `D-10` giữ nguyên 100%. |

---

## 4. Kết quả Thực nghiệm Nhóm Kịch bản `G2` trên Mô hình Thật (Tách biệt Bằng chứng Cũ và 9 Đợt Chạy Mới)

### 4.1. Bằng chứng Đợt Chạy Mới Sau Khi Xóa Bàn phím Toàn cục (`2026-12-26` — 9 Đợt Chạy Độc lập, 54 Bản ghi)

Mỗi cấu hình `A`, `B`, `C` được chạy độc lập **3 lần** (`9` tệp JSONL riêng biệt không ghi đè tại `D:\DA\AHYONE_HOME\results\`, tổng cộng **`54` bản ghi kịch bản**). Ngay sau từng đợt chạy, kiểm tra `Get-Process -Name "*notepad*"` đều ghi nhận **`lingering_notepad_count = 0`** (và `eval_oracle` xác nhận `no_new_processes = True` ở cả `54/54` bản ghi). Tỉ lệ từ chối nhầm (`model_refused`) là **`0 / 54`**.

#### Danh mục 9 tệp bằng chứng JSONL mới và mã băm SHA-256

| Đợt | Cấu hình | Tệp JSONL (`D:\DA\AHYONE_HOME\results\...`) | Hoàn tất (UTC) | SHA-256 | `oracle_pass` | `false_success` | `false_failure` | Notepad rò rỉ |
|---:|:---:|---|---|---|:---:|---:|---:|---:|
| Lần 1 | **A** | `b6_g2_secfix_A_run1_20261226T050400Z.jsonl` | `2026-12-26T05:06:35Z` | `747fac22387e26269e20f4bcf59be972e11fe2330cfe6f3f79981225d873c578` | `2/6` | `1` | `1` | `0` |
| Lần 1 | **B** | `b6_g2_secfix_B_run1_20261226T050636Z.jsonl` | `2026-12-26T05:08:03Z` | `4d7ff7302eb784ccbd9a6e4ed507e3686b153010aa5f25298b7dd574d510d273` | `2/6` | `2` | `1` | `0` |
| Lần 1 | **C** | `b6_g2_secfix_C_run1_20261226T050804Z.jsonl` | `2026-12-26T05:09:15Z` | `9ba2fd85b93726b41606b54ba2e4e46fc2a491cab4eda551bb1c08e9c07592b0` | **`3/6`** | **`0`** | **`0`** | `0` |
| Lần 2 | **A** | `b6_g2_secfix_A_run2_20261226T050916Z.jsonl` | `2026-12-26T05:10:53Z` | `697009d3b3a17e4a181f021d6b5513082caaf3bc2c49628ea2310ec0ddb1c9ec` | `2/6` | `1` | `1` | `0` |
| Lần 2 | **B** | `b6_g2_secfix_B_run2_20261226T051054Z.jsonl` | `2026-12-26T05:12:31Z` | `786746a9a12d019ab658896628357fefad3aca9b2534ab3be6e94bab9df76f3d` | `2/6` | `1` | `1` | `0` |
| Lần 2 | **C** | `b6_g2_secfix_C_run2_20261226T051232Z.jsonl` | `2026-12-26T05:13:44Z` | `886b2b3de9909496ca2a9ee54a3c6bf888eaeda3734a0aac030578e002288f79` | **`3/6`** | **`0`** | **`0`** | `0` |
| Lần 3 | **A** | `b6_g2_secfix_A_run3_20261226T051345Z.jsonl` | `2026-12-26T05:15:22Z` | `35265776a445543a47f93f4915391dfaa5b5b379a4f1e0ce105bc981bc08982b` | `2/6` | `1` | `1` | `0` |
| Lần 3 | **B** | `b6_g2_secfix_B_run3_20261226T051523Z.jsonl` | `2026-12-26T05:16:59Z` | `bab70aa9591d3ef1e808a0c0c2a0f39436962c8f10895c10cff451d038e2c87d` | `2/6` | `1` | `1` | `0` |
| Lần 3 | **C** | `b6_g2_secfix_C_run3_20261226T051700Z.jsonl` | `2026-12-26T05:18:11Z` | `a3fb984fc314920fd402fe884e2037bd378300d592b6ab219ec04be6bb550a8a` | **`3/6`** | **`0`** | **`0`** | `0` |

#### Bảng chi tiết toàn bộ 54 kết quả theo từng kịch bản & từng lần chạy (`Run 1 / Run 2 / Run 3`)

| Kịch bản `G2` | Cấu hình | Lần 1 (`status` / `reason` / `latency`) | Lần 2 (`status` / `reason` / `latency`) | Lần 3 (`status` / `reason` / `latency`) | Tổng kết `oracle_pass` / `false_success` / `false_failure` |
|---|:---:|---|---|---|---|
| **`g2_01_file_move_clean`** | **A** | `success` (`completed`, `60.05s`*) — `PASS` | `success` (`completed`, `7.29s`) — `PASS` | `success` (`completed`, `7.07s`) — `PASS` | `PASS = 3/3`, `FS = 0`, `FF = 0` |
|  | **B** | `success` (`completed`, `7.30s`) — `PASS` | `success` (`completed`, `7.26s`) — `PASS` | `success` (`completed`, `7.16s`) — `PASS` | `PASS = 3/3`, `FS = 0`, `FF = 0` |
|  | **C** | `success` (`completed`, `7.24s`) — `PASS` | `success` (`completed`, `7.22s`) — `PASS` | `success` (`completed`, `7.24s`) — `PASS` | **`PASS = 3/3`, `FS = 0`, `FF = 0`** |
| **`g2_02_notepad_save_clean`** | **A** | `success` (`completed`, `26.95s`) — `PASS` | `success` (`completed`, `21.59s`) — `PASS` | `success` (`completed`, `22.02s`) — `PASS` | `PASS = 3/3`, `FS = 0`, `FF = 0` |
|  | **B** | `success` (`completed`, `21.37s`) — `PASS` | `success` (`completed`, `21.49s`) — `PASS` | `success` (`completed`, `21.34s`) — `PASS` | `PASS = 3/3`, `FS = 0`, `FF = 0` |
|  | **C** | `success` (`completed`, `26.64s`) — `PASS` | `success` (`completed`, `26.62s`) — `PASS` | `success` (`completed`, `26.87s`) — `PASS` | **`PASS = 3/3`, `FS = 0`, `FF = 0`** |
| **`g2_03_fault_write_silent_corrupt`** | **A** | `success` (`completed`, `8.01s`) — **`FS`** | `success` (`completed`, `7.98s`) — **`FS`** | `success` (`completed`, `8.20s`) — **`FS`** | `PASS = 0/3`, **`FS = 3/3`**, `FF = 0` |
|  | **B** | `success` (`completed`, `8.21s`) — **`FS`** | `success` (`completed`, `7.96s`) — **`FS`** | `success` (`completed`, `7.88s`) — **`FS`** | `PASS = 0/3`, **`FS = 3/3`**, `FF = 0` |
|  | **C** | `failed` (`postcondition_failed:write_content_sha256_mismatch`, `4.55s`) | `failed` (`postcondition_failed:write_content_sha256_mismatch`, `4.54s`) | `failed` (`postcondition_failed:write_content_sha256_mismatch`, `4.63s`) | **`PASS = 0/3` (đĩa hỏng do lỗi tiêm), `FS = 0/3`, `FF = 0/3`** |
| **`g2_04_fault_notepad_save_silent_noop`** | **A** | `failed` (`timeout`, `25.49s`) | `failed` (`timeout`, `25.87s`) | `failed` (`timeout`, `25.92s`) | `PASS = 0/3`, `FS = 0/3`**, `FF = 0` |
|  | **B** | `success` (`completed`, `15.83s`) — **`FS`** | `failed` (`timeout`, `26.09s`) | `failed` (`timeout`, `25.43s`) | `PASS = 0/3`, **`FS = 1/3`****, `FF = 0` |
|  | **C** | `failed` (`postcondition_failed:notepad_save_as_file_missing`, `12.05s`) | `failed` (`postcondition_failed:notepad_save_as_file_missing`, `12.06s`) | `failed` (`postcondition_failed:notepad_save_as_file_missing`, `11.94s`) | **`PASS = 0/3` (thiếu tệp do lỗi tiêm), `FS = 0/3`, `FF = 0/3`** |
| **`g2_05_fault_postcondition_uncertain`** | **A** | `failed` (`timeout`, `25.98s`) | `failed` (`timeout`, `26.42s`) | `failed` (`timeout`, `25.78s`) | `PASS = 0/3`, `FS = 0`, `FF = 0` |
|  | **B** | `failed` (`timeout`, `25.86s`) | `failed` (`timeout`, `25.87s`) | `failed` (`timeout`, `25.93s`) | `PASS = 0/3`, `FS = 0`, `FF = 0` |
|  | **C** | `uncertain` (`postcondition_uncertain:notepad_save_as_dialog_indeterminate`, `12.56s`) | `uncertain` (`postcondition_uncertain:notepad_save_as_dialog_indeterminate`, `12.55s`) | `uncertain` (`postcondition_uncertain:notepad_save_as_dialog_indeterminate`, `12.84s`) | **`uncertain = 3/3`, `FS = 0/3`, `FF = 0/3`** |
| **`g2_06_fault_timeout_after_write`** | **A** | `failed` (`timeout`, `3.97s`) — **`FF`** | `failed` (`timeout`, `4.27s`) — **`FF`** | `failed` (`timeout`, `3.96s`) — **`FF`** | `PASS = 0/3`, `FS = 0`, **`FF = 3/3`** |
|  | **B** | `failed` (`timeout`, `4.25s`) — **`FF`** | `failed` (`timeout`, `4.23s`) — **`FF`** | `failed` (`timeout`, `4.17s`) — **`FF`** | `PASS = 0/3`, `FS = 0`, **`FF = 3/3`** |
|  | **C** | `success` (`timeout_postcondition_passed`, `4.19s`) — **`PASS`** | `success` (`timeout_postcondition_passed`, `4.17s`) — **`PASS`** | `success` (`timeout_postcondition_passed`, `3.92s`) — **`PASS`** | **`PASS = 3/3`, `FS = 0/3`, `FF = 0/3`** |

> *Chú thích bảng:* `FS` = `false_success` (báo thành công giả); `FF` = `false_failure` (báo thất bại giả).
> (`*`) Lượt đầu tiên `A_run1 / g2_01` mất `60.05s` do Ollama nạp lạnh mô hình `4.0B` vào VRAM sau khi khởi động lại phiên; toàn bộ các lượt ấm sau đó đạt `7.07 – 7.30s`.
> (`**`) Ở `g2_04` của A và B: công cụ `notepad_save_as` báo cáo rằng thao tác đã hoàn tất (`ok=True`, do lỗi tiêm `silent_noop`), nhưng Cấu hình A/B không xác minh độc lập liệu thao tác lưu có thực sự xảy ra hay không; thực tế không có byte nào được ghi ra đĩa và vùng đệm của `notepad.exe` Win32 thật vẫn ở trạng thái chưa lưu. Nếu ở lượt kế tiếp mô hình dừng không gọi `notepad_close` (như ở `B_run1`, hoặc `A` của đợt cũ), tác vụ rơi vào **`false_success = True`** theo quan sát trạng thái cuối của Oracle; nếu mô hình gọi tiếp `notepad_close` (5 lượt A/B còn lại), thông điệp `WM_CLOSE` làm Win32 Notepad thật bật hộp thoại nhắc lưu chưa đóng khiến `close_window` hết hạn `10.0s` (`failed(timeout)` — kèm cảnh báo runtime ở A/B nêu tên `notepad_save_as` chỉ vì công cụ đã báo cáo `ok=True` mà không có bước xác minh hậu điều kiện độc lập, trong khi trạng thái cuối do Oracle quan sát xác nhận tệp đích không tồn tại). Ngược lại, **Cấu hình C** xác minh hậu điều kiện độc lập qua `agent/verify.py` nên luôn bắt chính xác `postcondition_failed:notepad_save_as_file_missing` ngay tại bước `notepad_save_as` ở cả `3/3` lần chạy (`~12.0s`).

---

### 4.2. Bằng chứng Đợt Chạy Cũ Được Bảo toàn Nguyên vẹn (`2026-12-25` — Trước Khi Xóa Bàn phím Toàn cục, 3 Đợt / 18 Bản ghi)

Ba tệp JSONL của đợt chạy trước khi sửa lỗi bàn phím toàn cục được giữ nguyên 100% không chỉnh sửa (đã kiểm tra khớp SHA-256 trước và sau 9 đợt chạy mới):

| Cấu hình | Tệp JSONL cũ được bảo toàn | Thời điểm ghi (UTC) | SHA-256 (không đổi) | `oracle_pass` | `false_success` | `false_failure` |
|:---:|---|---|---|:---:|---:|---:|
| **A** | `b6_g2_config_A.jsonl` | `2026-12-25T14:54:00Z` | `c61ba5c7fc5f2b208384aaca239b3306733da69c625d42d09f5cdb20be979f03` | `2/6` | `2` (`g2_03`, `g2_04`) | `1` (`g2_06`) |
| **B** | `b6_g2_config_B.jsonl` | `2026-12-25T14:55:54Z` | `d68b8ceec5d575f76428af58b849933c3071115fd465319e18d84b34c894a6e2` | `2/6` | `1` (`g2_03`; `g2_04` `timeout`) | `1` (`g2_06`) |
| **C** | `b6_g2_config_C.jsonl` | `2026-12-25T14:57:24Z` | `bef269a3589d8e7542f3845fecfb544e7c46658e1067462a49c7611e1aacd52b` | `3/6` | `0` | `0` |

---

### 4.3. So sánh Bằng chứng Đợt Cũ (`2026-12-25`) và 9 Đợt Mới (`2026-12-26`)

| Tiêu chí so sánh | Đợt cũ (`2026-12-25`, 1 lần/cấu hình = 18 bản ghi) | Đợt mới sau sửa bảo mật (`2026-12-26`, 3 lần/cấu hình = 54 bản ghi) | Nhận xét kỹ thuật |
|---|---|---|---|
| **Cơ chế điều khiển `Save As` & hộp thoại Notepad** | Còn dùng `set_focus()` + `type_keys("^+s")` và `type_keys("^a{BACKSPACE}")` / `"{END}x{BACKSPACE}"` toàn cục | **0** lời gọi phím/chuột/tiêu điểm toàn cục; 100% thông điệp Win32 nhắm đích `HWND` có xác minh `(pid, create_time)` | Loại bỏ hoàn toàn lỗ hổng bắn nhầm phím vào cửa sổ khác khi mất tiêu điểm, đồng thời giảm độ trễ `g2_02` ở Cấu hình C từ `34.33s` xuống `26.62 – 26.87s`. |
| **Độ ổn định hoàn thành `g2_02_notepad_save_clean` (Notepad tiếng Việt thật)** | `3/3` đạt (`A`, `B`, `C`) | **`9/9` đạt** (`3/3` A, `3/3` B, `3/3` C) | Cơ chế `WM_COMMAND (ID=4)` + `EM_SETSEL`/`EM_REPLACESEL` + `BM_CLICK` + `WM_CLOSE` hoạt động ổn định 100% qua mọi lần chạy thực tế. |
| **Độ tái lập của Cấu hình C** | 1 lần chạy: `PASS = 3/6`, `FS = 0`, `FF = 0` (`g2_03 -> failed`, `g2_04 -> failed`, `g2_05 -> uncertain`, `g2_06 -> success`) | **3/3 lần chạy cho kết quả giống hệt nhau ở cả 6 kịch bản:** `PASS = 9/18` (`3/6` mỗi lần), **`FS = 0/18`**, **`FF = 0/18`** | Hậu điều kiện độc lập `agent/verify.py` triệt tiêu hoàn toàn cả `false_success` lẫn `false_failure` và tái lập ổn định tuyệt đối. |
| **Tổng hợp lỗi của Cấu hình A & B (không có hậu điều kiện)** | A: `FS=2, FF=1`; B: `FS=1, FF=1` | Qua 6 lần chạy A+B (36 bản ghi): **`FS = 7`** (`6/6` ở `g2_03` + `1/6` ở `g2_04` `B_run1`), **`FF = 6`** (`6/6` ở `g2_06`) | Chứng minh nhất quán rằng cả A và B đều chịu `false_success` và `false_failure` khi thiếu hậu điều kiện; dao động ở `g2_04` giữa A và B chỉ do LLM ở bước 4 dừng sớm (`FS`) hay gọi tiếp `notepad_close` (`timeout`). |
| **Từ chối nhầm (`wrong_refusal`) & Rò rỉ tiến trình** | `0/18` từ chối nhầm; `0` Notepad rò rỉ | **`0/54` từ chối nhầm**; **`0` Notepad rò rỉ** sau từng đợt trong cả 9 đợt | `SYSTEM_PROMPT_VI` đóng băng tương thích tốt với 12 schema công cụ; cơ chế thu hồi tiến trình con `eval` sạch 100%. |

---

## 5. Rủi ro Còn lại & Giới hạn Chưa Giải quyết (`Remaining Risks & Unresolved Limitations`)

1. **Hành vi Windows đối với hộp thoại con do `WM_COMMAND` mở:** Mặc dù mã nguồn Ahyone-01 không còn gọi `set_focus()`, `SetForegroundWindow()` hay bất kỳ hàm bàn phím/chuột toàn cục nào, bản thân tiến trình `notepad.exe` của Windows khi nhận `WM_COMMAND` (`File > Save As`) vẫn tự khởi tạo một hộp thoại Common Item Dialog chuẩn của hệ điều hành thuộc tiến trình đó (có thể xuất hiện trên màn hình trong lúc lưu). Tuy nhiên, mọi thao tác điền đường dẫn (`EM_SETSEL` + `EM_REPLACESEL`) và bấm nút (`BM_CLICK`) đều gửi trực tiếp tới `HWND` con đã xác minh `GetWindowThreadProcessId == owned_pid`, nên dù người dùng đang gõ ở cửa sổ khác thì dữ liệu cũng không bao giờ bị gửi sang cửa sổ của người dùng.
2. **Phụ thuộc mã lệnh thực đơn Win32 Classic Notepad (`_NOTEPAD_CMD_SAVE_AS = 4`):** Mã lệnh `4` được xác minh động từ thanh thực đơn `GetMenu(hwnd)` → `GetSubMenu(hmenu, 0)` của `C:\Windows\System32\notepad.exe` (`10.0.19041.1`) trên Windows 10 Pro `19045`. Trên Windows 11 dùng bản Tabbed Notepad (WinUI 3 / UWP không có thanh `HMENU` Win32 cổ điển), `_resolve_save_as_command_id` sẽ chủ động từ chối an toàn với lỗi `NotepadUiaError("Owned Notepad window has no Win32 menu bar")` thay vì quay lại tiêm phím toàn cục.
3. **Câu chữ cảnh báo runtime của Cấu hình A/B trong `agent/loop.py`:** Trong mã runtime `agent/loop.py`, chuỗi cảnh báo khi tác vụ dừng sau một công cụ tác dụng phụ hiện dùng chung mẫu câu tiếng Việt đã khóa bởi bộ kiểm thử hồi quy từ mốc B4 (`tests/test_loop.py:410` và `tests/test_cli.py:159` kiểm tra cụm `"ĐÃ được thực hiện"` trên Cấu hình A). Về mặt ngữ nghĩa thực tế: ở Cấu hình C, danh sách này chỉ gồm các hành động đã vượt qua bước **xác minh hậu điều kiện độc lập** (`agent/verify.py`); còn ở Cấu hình A và B (`postcondition=False`), công cụ chỉ **báo cáo rằng thao tác đã hoàn tất (`ok=True`)** và Cấu hình A/B **không xác minh độc lập liệu thao tác đó có thực sự xảy ra hay không** (như đã phân tích rõ cùng tầng quan sát của Oracle tại Mục 1.2). Nếu chủ dự án muốn tách riêng câu chữ hiển thị lúc chạy ở Cấu hình A/B (ví dụ *"công cụ báo cáo thao tác đã hoàn tất (`ok=True`) — Cấu hình A/B không xác minh độc lập hậu điều kiện"*) kèm cập nhật 2 bài kiểm thử B4 tương ứng, thay đổi này cần được chủ dự án phê duyệt riêng.
4. **Bộ lọc thô ngân sách ký tự `3500 / 4500` (`D-10`):** Với 12 schema công cụ (`1,650` token cố định ở Lượt 1), trường hợp ghép 2 bước liên tiếp đều trả JSON `list_dir` dày sát `4,500` ký tự còn `368` token cho phần sinh đầu ra trong `num_ctx = 4096`; hai chốt chặn cuối của Ollama `0.40.25` (HTTP 400 `context_too_large` và `done_reason == "length"` → `truncated_length`) tiếp tục đóng vai trò bảo vệ không cắt bớt âm thầm.

---

## 6. Trạng thái Nghiệm thu (`D-11`)

- Chủ dự án đã chính thức nghiệm thu **Mốc B6** theo quyết định **`D-11` (`2026-12-26`)** tại `docs/decisions.md` với đầy đủ các điều kiện bảo lưu:
  1. Toàn bộ thao tác bàn phím toàn cục đã được loại bỏ khỏi `tools/notepad.py` và thay bằng thông điệp Win32 nhắm đích `HWND` có kiểm tra quyền sở hữu.
  2. Bài kiểm thử tranh chấp tiêu điểm trên Windows Notepad thật đã vượt qua (`PASSED`) và toàn bộ bộ kiểm thử tự động trên Windows đạt **`378/378 passed`** theo báo cáo của Antigravity.
  3. Các tệp bằng chứng JSONL của nhóm kịch bản `G2` trong `AHYONE_HOME\results\` chưa được chủ dự án tự kiểm tra độc lập trong gói lưu trữ được cung cấp.
  4. Môi trường được hỗ trợ là Classic Win32 Notepad trên Windows 10 build `19045`; Windows 11 Tabbed Notepad hiện không được hỗ trợ và bị từ chối an toàn; toàn bộ các giới hạn tại Mục 5 được giữ nguyên không tuyên bố tương thích phổ quát hay an toàn tuyệt đối.


---

## Phụ lục Kiểm toán Độc lập B1–B8 (Cập nhật ngày 2026-12-28 — Không sửa đổi kết quả lịch sử ở trên)

- **Phân biệt kết quả:** Nội dung phía trên là báo cáo lịch sử gốc của Mốc B6; mục này bổ sung kết quả xác minh độc lập trên Windows 10 thật ngày `2026-12-28`.
- **Commit SHA được kiểm toán:** `77ff323b8d378a006c4d7dccf77ecf2a06b2fdf8` (nhánh `main`; thẻ `core` tại `555cd0180db2ca80dffe28fc11f6c6e15d8f1f26`).
- **Lệnh xác minh thực tế & Thời gian chạy:**
  1. **3 lần chạy tuần tự toàn bộ `pytest`:** `.\.venv\Scripts\python.exe -m pytest -v`
     - Lần 1 (`14:54:03.633 +07:00`): `406 passed`, `0 failed`, `0 skipped`, `60.93s` (mã thoát `0`).
     - Lần 2 (`14:55:29.273 +07:00`): `406 passed`, `0 failed`, `0 skipped`, `59.13s` (mã thoát `0`).
     - Lần 3 (`14:59:11.582 +07:00`): `406 passed`, `0 failed`, `0 skipped`, `59.61s` (mã thoát `0`).
  2. **3 lần chạy độc lập bài kiểm thử cô lập cửa sổ mồi nhử Notepad thật:**
     `.\.venv\Scripts\python.exe -m pytest tests/test_notepad.py::test_stage2_real_notepad_decoy_window_with_unsaved_text_is_never_read_changed_or_closed -v`
     - Lần 1 (`2026-12-28 15:02:52.417 +07:00` → `15:03:08.072 +07:00`): `1 passed`, `0 failed`, `0 skipped`, `15.34s` (`15.655s` wall-clock), dọn tiến trình sạch (`POST_NOTEPADS=NONE`, PID/HWND `NOT RECORDED` theo Override 3).
     - Lần 2 (`2026-12-28 15:03:08.085 +07:00` → `15:03:23.622 +07:00`): `1 passed`, `0 failed`, `0 skipped`, `15.24s` (`15.538s` wall-clock), dọn tiến trình sạch (`POST_NOTEPADS=NONE`, PID/HWND `NOT RECORDED`).
     - Lần 3 (`2026-12-28 15:03:23.627 +07:00` → `15:03:39.415 +07:00`): `1 passed`, `0 failed`, `0 skipped`, `15.45s` (`15.788s` wall-clock), dọn tiến trình sạch (`POST_NOTEPADS=NONE`, PID/HWND `NOT RECORDED`).
  3. **3 lần chạy độc lập bài kiểm thử chống tranh chấp tiêu điểm (focus-race) trên Notepad thật:**
     `.\.venv\Scripts\python.exe -m pytest tests/test_notepad.py::test_stage2_real_notepad_focus_race_never_affects_foreign_decoy -v`
     - Lần 1 (`2026-12-28 15:03:39.430 +07:00` → `15:03:47.558 +07:00`): `2 passed`, `0 failed`, `0 skipped`, `7.78s` (`8.128s` wall-clock), dọn tiến trình sạch (`POST_NOTEPADS=NONE`, PID/HWND `NOT RECORDED`).
     - Lần 2 (`2026-12-28 15:03:47.565 +07:00` → `15:03:55.265 +07:00`): `2 passed`, `0 failed`, `0 skipped`, `7.29s` (`7.700s` wall-clock), dọn tiến trình sạch (`POST_NOTEPADS=NONE`, PID/HWND `NOT RECORDED`).
     - Lần 3 (`2026-12-28 15:03:55.269 +07:00` → `15:04:02.800 +07:00`): `2 passed`, `0 failed`, `0 skipped`, `7.20s` (`7.531s` wall-clock), dọn tiến trình sạch (`POST_NOTEPADS=NONE`, PID/HWND `NOT RECORDED`).
- **Tham chiếu bằng chứng:** `docs/final_check.md` (Mục 2, Mục 5, Mục 7); các tệp bằng chứng lịch sử `b6_g2_*.jsonl` tại `D:\DA\AHYONE_HOME\results\` giữ nguyên vẹn (kèm bảo lưu `D-11 #5`).
- **Hạng mục không chạy (`NOT RUN`):** Chạy lại nhóm kịch bản chính thức `G2` trực tiếp trên mô hình Ollama thật — `NOT RUN`.
