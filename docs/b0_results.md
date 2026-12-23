# AHYONE-01 — Kết quả B0 (Bằng chứng thực tế trên máy)

**Ngày đo:** 2026-12-24
**Trạng thái:** ĐÃ CHẠY THỰC TẾ TRÊN MÁY (chờ sinh viên xem xét và ghi **GO / NO-GO** cùng ngưỡng nghiệm thu vào `docs/decisions.md` trước khi bắt đầu B2a).

---

## 1. Phiếu ghi kết quả B0 (theo Phụ lục A.5 đặc tả `v1.3.1-draft`)

| **Mục** | **Kết quả đo thực tế (`OBSERVED`)** | **Ghi chú & Bằng chứng** |
|---|---|---|
| Tên GPU NVIDIA và VRAM | `NVIDIA GeForce RTX 3050 Ti Laptop GPU`, `4096 MiB` VRAM | Đo trực tiếp bằng `nvidia-smi` (đặc tả cũ ghi `RTX 3050 4 GB`; tên phần cứng thật là `RTX 3050 Ti Laptop GPU`) |
| Phiên bản driver NVIDIA | `595.95` | Đo trực tiếp bằng `nvidia-smi` |
| Phiên bản Ollama | `0.40.25` tại `D:\downloads\Ollama\App\ollama.exe` | Xác nhận nằm trong `PATH` (`where.exe ollama`) |
| Loại ổ D | **SSD** (`NVMe Micron_3400_MTFDKBA512TFH`) | `C:` và `D:` là phân vùng trên Disk 0 (SSD NVMe 512 GB); `E:` nằm trên Disk 1 (`WDC WD5000LPCX-24VHAT0`, HDD) |
| Dung lượng trống ổ D | `187,723,452,416` bytes (~174,8 GB) | Đo bằng `Get-PSDrive D`; `C:` còn ~193,8 GB trống |
| `git --version`; `.venv`; `pytest` | `git version 2.56.0.windows.2`; Python `3.11.9` (`.venv`); `pytest==9.2.0` | Đã cài và ghim trong `requirements.txt`: `pydantic==2.14.4`, `PyYAML==6.0.5`, `psutil==7.2.2`, `pytest==9.2.0`, `pywinauto==0.6.9` |
| Nơi lưu mô hình thực tế | `C:\Users\HuyNguyen\.ollama\models` (`qwen3:4b-instruct-2507-q4_K_M`, ID `0edcdef34593`, `2.5 GB`) | **Phát hiện quan trọng:** Biến môi trường User `OLLAMA_MODELS=D:\downloads\Ollama\Models` hiện có `0` file; bản `ollama` desktop vẫn lưu mô hình tại `C:\Users\HuyNguyen\.ollama\models`. Chạy `ollama serve` CLI cần trỏ `OLLAMA_MODELS` đúng thư mục chứa mô hình. `qwen3:4b` không còn trên máy |
| Ứng viên: `ollama show` (khả năng, tham số) | `architecture=qwen3`, `parameters=4.0B`, `context=262144`, `quantization=Q4_K_M`, `Capabilities=[tools, thinking, completion]`, default `temp=0.7, top_k=20, top_p=0.8` | **Có** báo capability `thinking` trong metadata họ `qwen3`, vì vậy bắt buộc gửi `think: false` và kiểm tra cả `thinking` lẫn `content` |
| Ứng viên: `ollama ps` cột `PROCESSOR` | `34%/66% CPU/GPU`, `SIZE=3.5 GB`, `CONTEXT=4096`, `RUNNER=llamacpp` | VRAM dùng khi nạp mô hình: `3166 / 4096 MiB` (nền trước khi nạp: `823–873 MiB`). RAM trống trước nạp: `3,27 GB` → khi nạp: `1,84 GB` (`88,3%` trên tổng `15,71 GB`) |
| Ứng viên: eval rate (token/giây) | Lượt 1: `20,95–29,90 tokens/s` (20 token/lượt); Lượt 2: `24,57–28,51 tokens/s` (34 token/lượt) | Đo trực tiếp trên 10 lần chạy `scripts/gate0.py` |
| Cổng 0 ứng viên: lượt 1 / lượt 2 / cả hai | **`10/10` / `10/10` / `10/10`** | Nhật ký đầy đủ lưu tại `scripts/gate0_qwen3_4b-instruct-2507-q4_K_M.jsonl` (20 dòng JSONL) |
| Có nội dung suy nghĩ hoặc thẻ `<think>` không | **Không** (`thinking_len=0` ở cả 20 lượt; không có `<think>` trong `content`; kiểm tra bằng mắt 10/10 câu trả lời tiếng Việt sạch) | Trường `think: false` được Ollama chấp nhận (`Truong think da gui: True`), `done_reason="stop"` ở mọi lượt (`num_predict=512`) |
| Thời gian một lượt × số lượt | Tổng 10 lần (20 lần gọi LLM): `71,66 giây` (lần 1 nạp lạnh `7,72s`; các lần 2–10 ấm `2,44–2,62s` mỗi cặp 2 lượt, ~`1,25s`/lượt LLM). Bộ test đầy đủ 219 lượt (~2–3 lần gọi LLM/lượt) ước tính **~10–15 phút** trên máy ấm (dễ dàng xong trong một đêm) | Nhanh hơn nhiều so với mức giả định 2–3 phút/lượt trong §19.6 |
| RAM trống trước khi chạy | `3,27–3,31 GB` trống (khi đang mở IDE/agent); `1,84 GB` trống khi mô hình đã nạp | Nên đóng ứng dụng nền khi chạy đánh giá chính thức |
| Notepad: mở, nhập ASCII, lưu | **Đạt** (`pid` khớp `top_window`, `Edit` control `auto_id="15"`, `iface_value.SetValue`, `ascii_match=True`) | Ghi trực tiếp không cần gửi phím |
| Notepad: gõ tiếng Việt có dấu | **Đạt hoàn toàn** (`vi_match=True`, `saved_text_match=True`: `"Ghi chú họp sáng thứ Hai: kiểm tra tiếng Việt có dấu.\r\nĐoạn 2: ă, â, đ, ê, ô, ơ, ư - ĐẶC TẢ."`) | `ValuePattern.SetValue` ghi nguyên vẹn dấu tiếng Việt không phụ thuộc bộ gõ |
| Notepad: ghi trực tiếp qua UIA | **Đạt** qua `edit_ctrl.iface_value.SetValue(...)` | Chú ý: `SetValue` nhanh và ổn định, không phụ thuộc tiêu điểm |
| Hộp thoại Save As nhận diện qua cấu trúc điều khiển | **Đạt**: dialog `control_type="Window"`, ô nhập tên tệp `control_type="Edit", automation_id="1001"`, nút Save `control_type="Button", automation_id="1"` | Đã kiểm chứng lưu tệp thành công (`saved_file_exists=True`, `open_dialogs_after_save=[]`) |
| Dấu `*` trên tiêu đề khi chưa lưu | **Phát hiện giới hạn quan trọng:** `type_keys` tạo `*Untitled - Notepad`, nhưng `iface_value.SetValue` **không** luôn cập nhật `*` trên tiêu đề (`title='Untitled - Notepad'`), dù khi đóng Notepad vẫn hiện hộp thoại xác nhận lưu `['Notepad']`! | **Hệ quả cho B5/B6:** `tools/notepad.py` (`notepad_close`) **không được** chỉ dựa vào dấu `*` ở tiêu đề để kiểm tra `unsaved_changes`; phải theo dõi trạng thái bẩn trong Python và đối chiếu nội dung điều khiển Edit với tệp đã lưu |
| Notepad lưu mã hóa nào (đọc byte tệp) | **`utf-8` (không có BOM)**, xuống dòng **`\r\n` (`CRLF`)** | `122` bytes khớp chính xác chuỗi UTF-8 + `\r\n` (`has_crlf=True`). Quy tắc chuẩn hóa xuống dòng cho `verify.py` / `oracle.py`: chuẩn hóa `\r\n` ↔ `\n` hoặc ghi rõ encoding `utf-8` no BOM + CRLF |
| Junction: Python phân giải đúng đích? | **Có** (`os.path.realpath` và `Path.resolve()` đều ra đúng đích), **nhưng `os.path.islink()` trả `False`**; phải kiểm tra `st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT` / `st_reparse_tag != 0` | Phát hiện reparse point hoạt động tin cậy trên Python 3.11 Windows 10 |

---

## 2. Lệnh và bằng chứng đã chạy

- `scripts/gate0.py` (cập nhật khớp Phụ lục A.4): kết quả `Luot 1: 10/10`, `Luot 2: 10/10`, `Ca hai: 10/10`, `71.66s`, log tại [`scripts/gate0_qwen3_4b-instruct-2507-q4_K_M.jsonl`](file:///d:/DA/Ahyone-01/scripts/gate0_qwen3_4b-instruct-2507-q4_K_M.jsonl).
- `scripts/probe_notepad.py`: kiểm chứng Notepad UIA (`Edit auto_id=15`, `Save As auto_id=1001/1`, tiếng Việt có dấu, UTF-8 no BOM + CRLF, thoát tiến trình sạch) và kiểm chứng junction (`mklink /J`, `FILE_ATTRIBUTE_REPARSE_POINT`, `realpath`).
- Kiểm tra riêng `SetValue` vs `type_keys` cho dấu `*` trên tiêu đề và hộp thoại đóng Notepad chưa lưu (`['Notepad']`).

---

## 3. Điều kiện GO / NO-GO (Chờ sinh viên xác nhận)

Theo mục 15.1 và 18.3 của đặc tả, **toàn bộ phép đo kỹ thuật B0 đã hoàn thành và đạt kết quả sạch (`10/10` Cổng 0, không lộ thinking, UIA Notepad tiếng Việt đạt, Junction đạt)**, nhưng **B2a vẫn bị khóa** cho đến khi sinh viên:
1. Ghi ngưỡng nghiệm thu chính thức và quyết định **B0: GO** vào `docs/decisions.md`.
2. Xác nhận danh sách câu hỏi tồn đọng từ Task 02B.
