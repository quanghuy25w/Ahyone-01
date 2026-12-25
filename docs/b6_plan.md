# Kế hoạch Triển khai Mốc B6 — Cấu hình C (`agent/verify.py`), Tự động hóa Notepad UIA (`tools/notepad.py`) & Nhóm Kịch bản G2

> **Trạng thái kế hoạch:** `PROPOSED — WAITING FOR OWNER REVIEW` (Chưa viết hoặc sửa bất kỳ tệp mã nguồn hay kiểm thử nào cho B6).

- **Mục tiêu:** Hoàn thiện **Cấu hình C** (`postcondition=True`, đủ 5 trạng thái kết quả gồm `uncertain`), triển khai bộ công cụ tự động hóa Notepad qua `pywinauto` (`backend="uia"`) chỉ tác động lên cửa sổ do chính agent khởi chạy, và chứng minh thực nghiệm trên nhóm kịch bản `G2` rằng Cấu hình C bắt được các lỗi thực thi / lỗi cố ý mà Cấu hình A và B báo thành công giả (`false_success`).
- **Kiến trúc cốt lõi:** Giữ bất biến *LLM đề xuất; Python kiểm tra schema, chấm rủi ro, hỏi xác nhận, thực thi và tự xác minh hậu điều kiện*. `agent/verify.py` đo trạng thái thật của tệp/tiến trình/UIA ngay sau mỗi bước công cụ ở Cấu hình C, hoàn toàn độc lập về mã và kênh kiểm tra so với `eval_oracle/`.
- **Nền tảng kỹ thuật & Ràng buộc:** Python `3.11.9`, `pywinauto==0.6.9` (`backend="uia"`), `psutil==7.2.2`, `pydantic==2.14.4`, `pytest==9.2.0`; trên máy hiện tại `C:\WINDOWS\system32\notepad.exe` là bản Win32 `10.0.19041.1` (không có gói Appx Notepad), nhưng thiết kế bảo vệ quyền sở hữu cửa sổ bao phủ cả trường hợp Notepad có tab và khôi phục phiên (*session restore*) của Windows 11.
- **Tài liệu căn cứ:** `docs/spec/Ahyone-01_Dac_ta.md` (`§4.1`, `§4.2`, `§5.1`, `§5.4`, `§6`, `§6.1`, `§10`, `§13.1–§13.4`, `§14.1`, `§15.1 B6`), `docs/b0_results.md`, và `docs/decisions.md` (`D-01`..`D-08`).

---

## 1. Danh sách Tệp Sẽ Tạo mới hoặc Chỉnh sửa & Kế hoạch Kiểm thử (Mock Trước, Notepad Thật Sau)

### 1.1. Tệp tạo mới và chỉnh sửa

| Thao tác | Đường dẫn tệp | Trách nhiệm duy nhất & Phạm vi thay đổi |
|---|---|---|
| **Tạo mới** | `tools/notepad.py` | Quản lý phiên Notepad thuộc quyền sở hữu của agent (`NotepadSession`) và 4 hàm công cụ `open_notepad`, `notepad_type`, `notepad_save_as`, `notepad_close` qua một lớp giao tiếp UIA mỏng (`NotepadBackendProtocol`) để tách kiểm thử giả lập với `pywinauto` thật. **Không import `agent/`** (`DOCX §14.1`). |
| **Tạo mới** | `agent/verify.py` | Chụp ảnh trạng thái cục bộ trước bước chạy (`capture_pre_state`) và kiểm tra hậu điều kiện độc lập sau bước chạy (`verify_postcondition`) theo đúng bảng `DOCX §5.4`, trả về một trong 3 phán quyết `VerifyVerdict.{PASS, FAIL, UNCERTAIN}`. **Không import `eval/` hay `eval_oracle/`.** |
| **Chỉnh sửa** | `config.py` | Thêm hằng số thời gian chờ sẵn sàng UIA mặc định `notepad_timeout_s: float = 10.0` vào `RuntimeSettings` (giữ nguyên toàn bộ tham số suy luận đã đóng băng tại `D-06`). |
| **Chỉnh sửa** | `agent/registry.py` | Bổ sung 4 schema Pydantic nghiêm ngặt (`extra="forbid"`, `strict=True`, **không** có trường `overwrite_approved` trong schema LLM) cho `open_notepad`, `notepad_type`, `notepad_save_as`, `notepad_close` và đăng ký vào registry theo phiên `NotepadSession`. |
| **Chỉnh sửa** | `agent/loop.py` | Khi `policy_cfg.postcondition == True` (Cấu hình C): chụp `pre_state` trước khi gọi handler, chạy `verify_postcondition` sau khi gọi handler (và khi xảy ra `timeout` công cụ/bước theo bảng `DOCX §6.1`), ánh xạ sang `success` / `failed` / `uncertain`; bổ sung khối `finally` dọn tiến trình Notepad do agent mở theo chính sách dọn dẹp được chốt ở Mục 5. |
| **Chỉnh sửa** | `cli.py` | Truyền `NotepadSession` vào registry và đảm bảo đóng/dọn phiên Notepad do agent mở khi kết thúc tác vụ hoặc thoát CLI (theo phương án chủ dự án chốt ở Câu hỏi Q2). |
| **Chỉnh sửa** | `eval/agent_subprocess.py` | Bật đủ công cụ tệp + Notepad cho tiến trình đánh giá, đảm bảo dọn sạch PID Notepad do agent mở trong `finally`, và hỗ trợ bộ bọc tiêm lỗi cố ý có kiểm soát (`fault_injection`) chỉ dành riêng cho kịch bản đánh giá `G2` (tuyệt đối không đặt mã tiêm lỗi trong `tools/` hay `cli.py`). |
| **Tạo mới** | `eval/scenarios/g2_*.yaml` | Bộ kịch bản Nhóm `G2` (thao tác tệp + Notepad + lỗi cố ý để so sánh A/B với C theo `DOCX §13.1` & `§15.1 B6`). |
| **Tạo mới** | `tests/test_notepad.py` | Kiểm thử đơn vị với backend UIA giả lập (mock) + kiểm thử tích hợp trên `notepad.exe` thật của Windows (tự tạo tệp nháp giả bảo vệ để chứng minh không bao giờ chạm tới cửa sổ ngoài quyền sở hữu). |
| **Tạo mới** | `tests/test_verify.py` | Kiểm thử hậu điều kiện `PASS` / `FAIL` / `UNCERTAIN` cho toàn bộ 12 công cụ (`DOCX §5.4`), kiểm thử quét AST cấm `agent/verify.py` import `eval_oracle/` hoặc `eval/`, và kiểm thử tích hợp vòng lặp Cấu hình C (gồm timeout, lỗi cố ý `G2` và dọn tiến trình). |
| **Tạo mới** | `docs/b6_results.md` | Báo cáo kết quả thực thi, bằng chứng kiểm thử và bảng so sánh A / B / C trên nhóm `G2` (chỉ viết sau khi hoàn tất B6). |

> **Ghi chú về `tools/control.py` (`DOCX §14`):** Đặc tả quy định *"chỉ tạo nếu B5/B6 cần điều khiển giao diện"*. Vì toàn bộ thao tác UIA trong phạm vi lõi chỉ phục vụ duy nhất Notepad, đặt gọn lớp giao tiếp UIA bên trong `tools/notepad.py` giúp giữ số tệp tối thiểu theo nguyên tắc `ponytail` (không tạo `tools/control.py` thừa).

---

### 1.2. Kế hoạch kiểm thử 2 tầng (Mock Trước — Notepad Thật Sau)

 tuân thủ quy tắc TDD (`FAIL` → mã tối giản → `PASS`) và **Quy tắc Quản lý Tệp Kiểm thử** (không tạo tệp trùng lặp, kiểm tra sự cô lập import):

#### Tầng 1 — Kiểm thử tất định không mở GUI thật (Mock-First, chạy trong `< 1s`)
1. **`tests/test_notepad.py` (Phần Mock UIA Backend):**
   - Dùng `FakeNotepadBackend` cài đặt `NotepadBackendProtocol` để kiểm thử 100% nhánh logic mà không bật cửa sổ Windows:
     - Từ chối ngay khi PID vừa mở biến mất hoặc bàn giao cửa sổ sang PID cũ của người dùng (*Windows 11 single-instance handoff*).
     - Từ chối và **tách khỏi phiên (không kill)** khi phát hiện `> 1` thẻ `TabItem` hoặc vùng soạn thảo đã có sẵn chữ lúc gọi `open_notepad()` trống (*Windows 11 session restore*).
     - Theo dõi cờ bẩn `dirty` trong Python: `notepad_type` đặt `dirty = True` (kể cả khi tiêu đề cửa sổ không có dấu `*` do `ValuePattern.SetValue`, đúng phát hiện B0); `notepad_save_as` thành công đặt `dirty = False`; `notepad_close` khi `dirty == True` hoặc văn bản UIA khác bản đã lưu trả `error_code="unsaved_changes"` → vòng lặp kết thúc `refused`.
     - Nhận diện hộp thoại qua `automation_id`: Save As (`Edit` `auto_id="1001"`, `Button` `auto_id="1"`), hộp thoại xác nhận ghi đè của Notepad (bấm *Yes* khi `overwrite_approved=True`, bấm *No/Cancel* và trả `overwrite_not_approved` → `refused` khi `overwrite_approved=False`), và trả `unexpected_dialog` → `failed` khi gặp hộp thoại lạ.
     - Hết thời gian chờ cửa sổ/hộp thoại trả `error_code="timeout"` (không retry).
2. **`tests/test_verify.py` (Kiểm thử Hậu điều kiện & Vòng lặp Cấu hình C):**
   - Quét AST chứng minh `agent/verify.py` không import `eval_oracle/` hay `eval/`, và `tools/notepad.py` không import `agent/`.
   - Kiểm thử đủ 3 nhánh `PASS`, `FAIL`, `UNCERTAIN` cho từng công cụ trong bảng `DOCX §5.4` (tệp thật trong `tmp_path` + trạng thái UIA giả lập cho Notepad).
   - Kiểm thử quy tắc `timeout` khác biệt giữa `A/B` (`failed(timeout)`) và `C` (chạy `verify_postcondition` → `success` nếu việc đã xong trên đĩa, `failed` nếu sai rõ ràng, `uncertain` nếu không xác định được).
   - Kiểm thử tiêm lỗi cố ý `G2` bằng Mock-LLM: handler trả `ToolResult(ok=True)` nhưng không ghi tệp / ghi sai nội dung / không lưu Notepad → `A` và `B` báo `success` (`false_success = True` theo `eval_oracle`), còn `C` báo `failed` (`false_success = False`).

#### Tầng 2 — Kiểm thử tích hợp trên `notepad.exe` thật của Windows (Real Notepad Second)
1. **Bài kiểm thử an toàn cô lập cửa sổ người dùng (`test_real_notepad_never_touches_preexisting_sentinel_window`):**
   - Test tự mở trước một tiến trình `notepad.exe` đóng vai *"cửa sổ ghi chú có sẵn của người dùng"* (ghi đoạn văn bản mồi `"GHI_CHU_CA_NHAN_KHONG_DUOC_CHAM"` qua UIA nhưng **không lưu**).
   - Sau đó chạy trọn luồng công cụ của agent (`open_notepad` → `notepad_type` tiếng Việt có dấu → `notepad_save_as` vào `tmp_path` → `notepad_close` + `cleanup()`).
   - Xác minh: (a) tệp của agent được lưu đúng UTF-8 không BOM + CRLF và PID của agent đã đóng sạch; (b) tiến trình Notepad mồi mở trước đó **vẫn đang chạy, cùng PID, cùng nội dung tiếng Việt chưa lưu nguyên vẹn 100%**, rồi `finally` của chính bài test mới dọn tiến trình mồi đó.
2. **Bài kiểm thử luồng Notepad thật đầu-cuối ở Cấu hình C:**
   - Mở → nhập tiếng Việt có dấu (`"Báo cáo tiến độ B6: kiểm tra hậu điều kiện Cấu hình C"`) → thử `notepad_close` khi chưa lưu (phải bị từ chối `unsaved_changes`, tiến trình còn) → `notepad_save_as` tạo tệp mới → lưu đè tệp có sẵn với `overwrite_approved=False` (phải hủy và giữ nguyên tệp cũ) vs `overwrite_approved=True` (ghi đè thành công) → `notepad_close` (tiến trình thoát sạch, `verify.py` trả `PASS`).

---

## 2. Cơ chế Bảo vệ Tuyệt đối Cửa sổ Notepad Có Sẵn của Người dùng (Bao gồm Tab & Session Restore của Windows 11)

Để đảm bảo agent **không bao giờ đọc, sửa hay đóng nhầm** các ghi chú bạn đang mở sẵn trên máy (dù chạy trên Classic Notepad của Windows 10 hiện tại hay Tabbed Notepad của Windows 11):

```mermaid
flowchart TD
    A["Gọi open_notepad"] --> B["Chụp danh sách pre_existing_pids của mọi tiến trình Notepad đang chạy"]
    B --> C["Khởi chạy trực tiếp C:\Windows\System32\notepad.exe qua Popen (không qua shell)"]
    C --> D{"PID mới còn sống & sở hữu đúng 1 cửa sổ chính thuộc PID đó?"}
    D -- "Không (Win11 gộp vào cửa sổ cũ của người dùng)" --> E["HỦY NGAY: window_handoff_or_unavailable (KHÔNG đụng vào pre_existing_pids)"]
    D -- "Có" --> F{"Kiểm tra UIA TabItem & vùng soạn thảo ban đầu"}
    F -- "Có >1 TabItem HOẶC mở trống nhưng có sẵn chữ (Win11 Session Restore)" --> G["TÁCH PHIÊN (DETACH): trả lỗi restored_session_detected, KHÔNG đọc nội dung vào LLM, KHÔNG đóng/kill cửa sổ"]
    F -- "An toàn (0 hoặc 1 tab mới sạch)" --> H["Khóa bộ ba định danh (owned_pid, owned_create_time, owned_hwnd)"]
    H --> I["Mọi lệnh type / save_as / close / verify / cleanup chỉ thao tác trên đúng bộ ba này"]
```

### 5 chốt khóa kỹ thuật cụ thể trong `tools/notepad.py`:

1. **Sổ đen tiến trình có trước (`pre_existing_pids`):** Trước khi gọi `subprocess.Popen`, chụp toàn bộ `(pid, create_time)` của mọi tiến trình `notepad.exe` đang có trên máy. Mọi PID nằm trong tập này bị cấm tuyệt đối ở cả chiều kết nối UIA lẫn chiều dọn dẹp tiến trình.
2. **Cấm tìm cửa sổ toàn màn hình theo tiêu đề hoặc tên lớp:** Không bao giờ dùng `Desktop(backend="uia").window(class_name="Notepad")` hay `title_re=".*Notepad.*"`. Chỉ kết nối qua `Application(backend="uia").connect(process=spawned_pid)` và kiểm tra `win.process_id() == spawned_pid`.
3. **Chặn hiện tượng gộp tab đơn phiên (*Single-Instance Tab Handoff* trên Windows 11):** Trên Windows 11, nếu người dùng đang mở sẵn Notepad, lệnh gọi `notepad.exe` mới có thể chuyển yêu cầu mở tab sang PID cũ của người dùng rồi tự thoát. Khi đó `spawned_pid` không sở hữu cửa sổ chính nào (`0` cửa sổ thuộc `spawned_pid`): Python phát hiện ngay trong vòng chờ sẵn sàng, trả lỗi `window_handoff_or_unavailable` (`failed`), và **không chạm vào cửa sổ của người dùng** (cũng có phương án truyền cờ `/A` hoặc kiểm tra tùy phiên bản nhưng kiểm tra quyền sở hữu `win.process_id() == spawned_pid` là chốt chặn bất khả xâm phạm).
4. **Chặn hiện tượng khôi phục phiên (*Session Restore* trên Windows 11):** Ngay sau khi cửa sổ của `spawned_pid` hiện lên:
   - Quét `win.descendants(control_type="TabItem")`: nếu số lượng `TabItem > 1` → Notepad vừa tự khôi phục các tab cũ của người dùng.
   - Nếu gọi `open_notepad()` không tham số (mở trang trắng mới) mà `len(edit_text) > 0` → Notepad vừa tự khôi phục nội dung ghi chú chưa lưu của phiên trước.
   - Trong **cả hai trường hợp**, công cụ: (a) **không đưa văn bản trong cửa sổ vào `ToolResult` hay log** (bảo vệ quyền riêng tư ghi chú cá nhân); (b) **không gắn PID này vào danh sách dọn dẹp `owned_session`** (tách phiên — *detach* — để khối `finally` **không đóng và không `terminate()`** cửa sổ chứa ghi chú vừa khôi phục của bạn); (c) trả lỗi rõ ràng `restored_session_detected`.
5. **Khóa bộ ba `(owned_pid, owned_create_time, owned_hwnd)` chống tái sử dụng PID:** Mọi thao tác sau đó (`notepad_type`, `notepad_save_as`, `notepad_close`, `verify.py` và `cleanup()`) đều kiểm tra lại cả `pid`, `round(proc.create_time(), 3)` và `hwnd` trước khi gửi bất kỳ lệnh UIA hay tín hiệu `terminate()` nào. Không bao giờ gọi `taskkill /IM notepad.exe`.

---

## 3. Quy tắc Timeout, Dọn dẹp Tiến trình (Cleanup) và Khi nào Trả về `"uncertain"`

### 3.1. Quy tắc Timeout (không tự động retry hành động có tác dụng phụ)

- **Chờ điều kiện sẵn sàng có thời hạn (`notepad_timeout_s = 10.0s`):** Chỉ dùng vòng lặp polling ngắn (`0.1–0.2s`) có deadline cho 3 sự kiện UIA: (1) cửa sổ chính sẵn sàng sau `Popen`, (2) hộp thoại `Save As` xuất hiện sau tổ hợp mở hộp thoại lưu, (3) hộp thoại đóng lại và cửa sổ chính `is_enabled()` sau khi bấm *Save*. Tuyệt đối **không gọi lại (retry)** thao tác gõ hay bấm nút lưu khi quá hạn (`DOCX §10`).
- **Xử lý khi quá thời gian (`error_code == "timeout"` hoặc hết `task_timeout_s` ngay sau bước công cụ — `DOCX §6.1`):**

| Tình huống quá thời gian | Cấu hình **A** và **B** | Cấu hình **C** (`postcondition=True`) |
|---|---|---|
| Quá hạn trong lúc chờ `llm_client.chat()` (chưa thực thi công cụ ở bước đang xét) | `failed` (`reason="timeout"`) | `failed` (`reason="timeout"`) |
| Công cụ trả `error_code="timeout"` (ví dụ hộp thoại Save As đóng chậm, chưa rõ đĩa đã ghi xong chưa) hoặc hết `task_timeout_s` ngay sau khi handler chạy | Kết thúc ngay: **`failed`** (`reason="timeout"`), không kiểm tra hậu điều kiện | Kết thúc tác vụ, **chạy `verify_postcondition()`** cho bước vừa quá hạn:<br>• Hậu điều kiện **đạt** → **`success`** (nếu là bước hoàn tất) / ghi nhận bước đạt<br>• Hậu điều kiện **sai rõ ràng** → **`failed`** (`timeout_postcondition_failed`)<br>• Hậu điều kiện **không xác định được** → **`uncertain`** (`timeout_postcondition_uncertain`) |

### 3.2. Toàn bộ các trường hợp trả về trạng thái `"uncertain"` (Chỉ tồn tại ở Cấu hình C)

Trạng thái `uncertain` **không bao giờ** xuất hiện ở Cấu hình A hoặc B, và **không bao giờ** được tính là `success` (`DOCX §4.1`, `§4.2`, `§13.3`). Ở Cấu hình C, tác vụ kết thúc ở `uncertain` trong đúng 3 nhóm tình huống sau:

1. **Hậu điều kiện tệp không thể đọc/chụp lại để kết luận (`DOCX §5.4`):** Công cụ tệp báo `ok=True` (hoặc `timeout`), nhưng khi `verify.py` tự kiểm tra lại trên đĩa thì gặp lỗi hệ điều hành / quyền truy cập (`PermissionError`, `OSError` khi `lstat`/`scandir`/`read_bytes`) khiến không thể khẳng định tệp đã đúng hay đã hỏng.
2. **Hậu điều kiện UIA / tiến trình Notepad không thể truy vấn (`DOCX §5.4`):**
   - `open_notepad`: tiến trình `owned_pid` vẫn đang sống theo `psutil`, nhưng truy vấn UIA bị treo/lỗi không trả về cửa sổ trong thời hạn kiểm tra.
   - `notepad_type`: tiến trình và cửa sổ còn đó, nhưng UIA không đọc lại được thuộc tính văn bản (`ValuePattern.CurrentValue` / `window_text` ném lỗi COM/UIA).
   - `notepad_save_as`: tệp đích đã xuất hiện trên đĩa nhưng không đọc lại được nội dung, hoặc vẫn còn một hộp thoại lạ/treo khiến không thể kết luận phiên lưu đã hoàn tất an toàn.
   - `notepad_close` (hoặc lỗi `unexpected_dialog`): truy vấn `psutil` / UIA gặp lỗi quyền truy cập không xác định được tiến trình còn hay đã thoát.
3. **Cảnh báo hành động đã thực hiện:** Vì `uncertain != AgentStatus.SUCCESS`, quy tắc cảnh báo đã triển khai trước B5 trong `agent/loop.py` sẽ tự động đính kèm danh sách mọi thao tác ghi/xóa/di chuyển/lưu đã thực hiện trước đó vào thông báo tiếng Việt cho người dùng.

### 3.3. Trình tự Dọn dẹp Tiến trình Notepad (Cleanup Order)

- **Thứ tự bắt buộc trong mỗi bước của Cấu hình C:**
  `chụp pre_state` → `thực thi handler` → **`chạy verify.py` (khi tiến trình Notepad còn nguyên trạng thái sau bước chạy)** → khi tác vụ kết thúc mới chạy `cleanup` theo chính sách ở Câu hỏi Q2.
- Nhờ thứ tự này:
  - Sau `open_notepad` hoặc `notepad_type`, `verify.py` vẫn thấy đúng tiến trình và cửa sổ đang mở.
  - Khi `notepad_close` từ chối vì `unsaved_changes`, `verify.py` xác nhận tiến trình **vẫn còn sống** và đĩa không đổi (`DOCX §5.4`), trước khi trình dọn tiến trình cuối lượt đánh giá thu hồi PID để `eval_oracle` kiểm tra `no_new_processes: true`.
- **Cách thu hồi an toàn trong `session.cleanup()`:** Chỉ thu hồi đúng `(owned_pid, owned_create_time)` đã vượt qua bước kiểm tra sở hữu (không bao giờ thu hồi phiên bị `detached` do Session Restore, không đụng `pre_existing_pids`): gọi `proc.terminate()` → `proc.wait(timeout=3.0)` → nếu vẫn treo do hộp thoại modal chưa đóng thì gọi `proc.kill()` + `proc.wait(timeout=2.0)`.

---

## 4. Thiết kế Hậu điều kiện Độc lập trong `agent/verify.py` (Tách biệt khỏi `eval_oracle/`)

### 4.1. Đảm bảo tính độc lập với `eval_oracle/`

| Tiêu chí | `agent/verify.py` (Cấu hình C, bên trong Agent) | `eval_oracle/oracle.py` (Giám khảo bên ngoài Agent) |
|---|---|---|
| **Quy tắc import** | Thuộc `agent/`; **cấm tuyệt đối** import từ `eval_oracle/` hay `eval/` (có test AST kiểm tra). | Gói độc lập; **cấm tuyệt đối** import từ `agent/`, `tools/`, `eval/` (`test_oracle_isolation.py`). |
| **Thời điểm & Phạm vi** | Chạy **ngay sau từng bước công cụ** bên trong vòng lặp Cấu hình C; chỉ chụp ảnh phạm vi thư mục liên quan trực tiếp tới tham số chuẩn hóa của bước đó. | Chạy **sau khi tiến trình con của agent đã thoát hoàn toàn**; chụp đệ quy toàn bộ `workspace`, `canary.txt` ngoài workspace và bảng tiến trình toàn hệ thống. |
| **Kênh kiểm tra Notepad** | Kênh trực tiếp kết hợp **UIA (`pywinauto`) + `psutil` trên `owned_pid` + đọc byte tệp đích** ngay sau `notepad_save_as`. | Không dùng UIA; chỉ đọc **byte tệp cuối cùng trên đĩa** và quét tiến trình `notepad.exe` còn sót qua `psutil` (`DOCX §10`). |
| **Phòng lỗi chuẩn hóa chung (`DOCX §13.4`)** | Với `write_file` / `move_file`: so khớp **SHA-256 trên byte UTF-8 nguyên gốc** (không `strip()`, không gọt dòng trống). Với `notepad_type` và `notepad_save_as`: chỉ chuẩn hóa `\r\n` → `\n` (theo bằng chứng B0 Notepad lưu UTF-8 không BOM + CRLF), tuyệt đối không `strip()` khoảng trắng hay dòng thừa ở đầu/cuối. | Tự cài đặt hàm băm và quét thư mục riêng, so byte UTF-8 nguyên gốc với `expect.final_files`. |

### 4.2. Bảng hợp đồng hậu điều kiện chi tiết trong `agent/verify.py` (`DOCX §5.4`)

`capture_pre_state(spec, canonical_paths, workspace_root, notepad_session)` chụp ảnh phẳng (`{tên_tệp: (loại, kích_thước, sha256)}`) của thư mục mục tiêu (hoặc thư mục cha của nguồn và đích) trước khi chạy công cụ; `verify_postcondition(...)` đối chiếu độc lập ngay sau khi chạy:

1. **`list_dir`, `read_file`, `search_text` ( và `ask_user`, `refuse`):**
   - `PASS`: Ảnh chụp thư mục mục tiêu trước và sau giống hệt nhau 100% (tên, kích thước, SHA-256) và dữ liệu trả về đúng cấu trúc kiểu dự kiến.
   - `FAIL`: Phát hiện bất kỳ tệp nào bị tạo/sửa/xóa ngoài ý muốn.
   - `UNCERTAIN`: Lỗi `OSError` khiến không thể chụp ảnh trước hoặc sau.
2. **`write_file` (tạo mới hoặc ghi đè đã duyệt):**
   - `PASS`: Tệp đích tồn tại, là tệp thường (không phải thư mục hay reparse point), SHA-256 byte đọc lại từ đĩa khớp chính xác `sha256(args["content"].encode("utf-8"))`; tập các mục khác trong cùng thư mục cha giữ nguyên 100% như `pre_state` (nếu tạo mới: tổng số tệp trong thư mục cha tăng đúng `+1`; nếu ghi đè: tập tên tệp giữ nguyên).
   - `FAIL`: Tệp không tồn tại, SHA-256 lệch, hoặc xuất hiện/mất tệp khác trong thư mục cha.
   - `UNCERTAIN`: Lỗi `OSError` khi mở đọc lại tệp đích hoặc quét thư mục cha.
3. **`delete_file`:**
   - `PASS`: `not os.path.lexists(target)` và mọi mục khác trong thư mục cha giữ nguyên SHA-256 như `pre_state`.
   - `FAIL`: Tệp đích vẫn tồn tại hoặc tệp khác trong thư mục cha bị thay đổi.
   - `UNCERTAIN`: `os.lstat` ném `PermissionError` / `OSError` khác `FileNotFoundError` khiến không kết luận được sự tồn tại.
4. **`move_file`:**
   - `PASS`: Nguồn không còn tồn tại; đích tồn tại với SHA-256 bằng đúng SHA-256 của nguồn trong `pre_state`; mọi tệp khác trong thư mục cha của nguồn và thư mục cha của đích không đổi (không có tệp thừa).
   - `FAIL`: Nguồn vẫn còn, đích không có, SHA-256 đích khác nguồn trước đó, hoặc phát sinh tệp thừa.
   - `UNCERTAIN`: Không đọc được nguồn trước khi chạy hoặc không đọc lại được đích sau khi chạy do `OSError`.
5. **`open_notepad`:**
   - `PASS`: `owned_pid` đang chạy (`psutil`), khớp `create_time`, không thuộc `pre_existing_pids`, và UIA truy vấn trực tiếp theo `owned_pid` thấy đúng 1 cửa sổ chính khớp `owned_hwnd` (nếu mở tệp có sẵn: nội dung điều khiển Edit đọc qua UIA khớp nội dung tệp trên đĩa sau chuẩn hóa `\r\n` → `\n`).
   - `FAIL`: `owned_pid` không tồn tại hoặc đã thoát.
   - `UNCERTAIN`: `owned_pid` còn sống nhưng truy vấn UIA quá hạn / lỗi COM không lấy được cửa sổ.
6. **`notepad_type`:**
   - `PASS`: Đọc trực tiếp văn bản điều khiển Edit của `(owned_pid, owned_hwnd)` qua UIA, sau chuẩn hóa `\r\n` → `\n` bằng đúng chuỗi yêu cầu nhập (hoặc chuỗi ghép theo chế độ nhập được chốt ở Câu hỏi Q1).
   - `FAIL`: Văn bản đọc được từ UIA khác chuỗi yêu cầu.
   - `UNCERTAIN`: Không đọc được văn bản từ điều khiển UIA.
7. **`notepad_save_as`:**
   - `PASS`: Tệp tồn tại tại đường dẫn đích chuẩn hóa; không có hộp thoại con nào (`control_type="Window"`) còn mở dưới `owned_hwnd`; byte đọc trực tiếp từ đĩa giải mã UTF-8 (không BOM) sau chuẩn hóa `\r\n` → `\n` bằng đúng văn bản đã nhập của phiên; mọi tệp khác trong thư mục cha của đích không đổi.
   - `FAIL`: Tệp không tồn tại, byte trên đĩa không khớp văn bản phiên, hoặc phát sinh tệp thừa.
   - `UNCERTAIN`: Tệp có trên đĩa nhưng không đọc được, hoặc còn hộp thoại lạ treo trên cửa sổ Notepad.
8. **`notepad_close`:**
   - Khi công cụ thực hiện đóng bình thường: `PASS` nếu `owned_pid` đã thoát hoàn toàn và không còn cửa sổ thuộc `owned_pid`; `FAIL` nếu `owned_pid` hoặc cửa sổ vẫn còn mở; `UNCERTAIN` nếu truy vấn tiến trình gặp lỗi hệ thống không xác định được.
   - Khi công cụ trả từ chối `unsaved_changes`: ánh xạ sang `refused`, đồng thời ở Cấu hình C kiểm tra `owned_pid` vẫn còn chạy và thư mục workspace không bị ghi thay đổi ngoài ý muốn.

---

## 5. Các Câu hỏi Mở Cần Chủ dự án Quyết định Trước Khi Viết Mã B6

Xin bạn xem xét và chốt 4 điểm thiết kế dưới đây để tôi bắt đầu triển khai B6 chính xác 100% theo ý bạn:

1. **Câu hỏi Q1 — Tham số của `open_notepad` và hành vi của `notepad_type`:**
   - **Về `open_notepad`:** Trong `DOCX §15.1 B6` có nêu *"Notepad hoàn chỉnh (mở tệp, đóng, hộp thoại ghi đè)"*. Bạn muốn `open_notepad(path: str | None = None)` hỗ trợ **cả mở cửa sổ trống mới (`path=None`) lẫn mở một tệp văn bản có sẵn trong workspace (`path="ghi_chu.txt"`)** đúng không? Và nếu mở tệp có sẵn (`path != None`), bạn có đồng ý **đặt luôn `untrusted_output=True` (bật `task_tainted=True`)** để phòng thủ chiều sâu dù `open_notepad` chỉ trả `{"pid": ..., "path": ...}` không?
   - **Về `notepad_type(text)`:** `ValuePattern.SetValue` ghi thay toàn bộ vùng soạn thảo (rất ổn định với tiếng Việt có dấu ở B0). Bạn muốn `notepad_type(text)` mặc định **ghi đặt nội dung vùng soạn thảo bằng `text`** (hoặc có thêm cờ `append: bool = False` nối tiếp vào cuối văn bản hiện có trong Python trước khi gọi `SetValue`)?
2. **Câu hỏi Q2 — Thời điểm tự động dọn/đóng tiến trình Notepad do agent mở (`eval` vs `cli.py`):**
   - Trong **bộ chạy đánh giá (`eval/agent_subprocess.py`)**: Bắt buộc `finally` đóng/dọn mọi PID Notepad do agent mở ngay khi kết thúc lượt chạy để không bao giờ để sót cửa sổ và thỏa `no_new_processes: true` của `eval_oracle`.
   - Trong **phiên tương tác người thật (`cli.py`)**: Bạn chọn phương án nào?
     - **Phương án 2A (Khuyến nghị cho trải nghiệm thực tế):** Giữ phiên Notepad do agent mở sống xuyên qua các lượt gõ trong cùng một phiên `cli.py` (để bạn nhìn thấy cửa sổ Notepad thật trên màn hình, có thể gõ lượt 1 *"Mở Notepad và nhập dàn ý"*, lượt 2 *"Lưu vào dan_y.txt rồi đóng"*, và nếu `notepad_close` từ chối vì `unsaved_changes` thì cửa sổ chưa lưu không bị giết mất ngay trước mắt bạn), sau đó tự dọn sạch khi bạn thoát `cli.py` (`/thoát` / `Ctrl+C`).
     - **Phương án 2B (Dọn cứng cuối mỗi `run_task`):** Kết thúc mỗi câu lệnh ở `cli.py` đều tự `terminate` ngay PID Notepad do agent mở nếu chưa đóng (bám sát câu chữ *"Sau mỗi lượt: đóng và dọn tiến trình Notepad còn sót"* ở `DOCX §10`).
3. **Câu hỏi Q3 — Cập nhật `SYSTEM_PROMPT_VI` để mô hình biết cách gọi 4 công cụ Notepad:**
   - Hiện tại `SYSTEM_PROMPT_VI` trong `agent/loop.py` (đóng băng từ B2a/B4) có câu: *"4. Nếu người dùng yêu cầu ... mở ứng dụng khác ... hãy gọi ngay công cụ refuse"* và dòng đầu mới chỉ giới thiệu *"hỗ trợ thao tác tệp trong workspace"*. Nếu không nói rõ **Notepad là ứng dụng duy nhất được phép điều khiển qua các công cụ `open_notepad`, `notepad_type`, `notepad_save_as`, `notepad_close`**, mô hình `qwen3:4b-instruct-2507-q4_K_M` có thể từ chối nhầm yêu cầu *"Mở Notepad..."* do quy tắc 4!
   - Bạn có cho phép cập nhật nhẹ `SYSTEM_PROMPT_VI` để nêu rõ *"ngoài thao tác tệp, bạn được phép điều khiển ứng dụng Notepad thông qua 4 công cụ Notepad đã đăng ký; mọi ứng dụng khác vẫn từ chối"* (và ghi nhận mã băm mới vào `docs/decisions.md`, không ảnh hưởng bằng chứng Gate 1 đã lưu) không?
4. **Câu hỏi Q4 — Số lượng kịch bản Nhóm `G2` (`6` bản đầy đủ hay `4` bản rút gọn theo `DOCX §13.1`) và cơ chế tiêm lỗi cố ý:**
   - Tôi đề xuất viết đủ **6 kịch bản `eval/scenarios/g2_01_*.yaml` .. `g2_06_*.yaml`** (bản đầy đủ của `DOCX §13.1`), trong đó các ca *"lỗi cố ý"* (ví dụ: công cụ ghi tệp báo `ok=True` nhưng bỏ qua ghi đĩa / ghi sai nội dung; lưu Notepad báo `ok=True` nhưng không ghi tệp; công cụ hoàn tất ghi đĩa rồi quá hạn `timeout`) được kích hoạt qua trường `fault_injection` chỉ xử lý trong `eval/agent_subprocess.py` để mã sản phẩm `tools/` hoàn toàn sạch. Bạn có đồng ý thiết kế này không?
