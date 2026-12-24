# AHYONE-01 — Nhật ký quyết định kỹ thuật và chuyển bước (`docs/decisions.md`)

Tệp này lưu các quyết định đã được chủ dự án (sinh viên) phê duyệt theo quy trình cổng B0–B8.

---

## D-01 — Nghiệm thu B0 (`GO`) và tiêu chí kỹ thuật Cổng 0 (2026-12-24)

- **Quyết định:** **B0 = GO** (đủ điều kiện mở khóa B2a).
- **Tiêu chí kỹ thuật áp dụng cho Cổng 0:**
  - `10/10` lượt gọi công cụ hợp lệ ở Lượt 1 (`tool_calls`).
  - `10/10` phản hồi tiếng Việt bám kết quả công cụ ở Lượt 2.
  - `0` trường hợp lộ nội dung suy nghĩ (`thinking` hoặc `<think>`).
  - `0` trường hợp bị cắt do giới hạn token (`done_reason == "length"`).
- **Bằng chứng thực tế (ghi trung thực, không gộp):**
  - Lần chạy trước phiên kiểm tra: sinh viên tự chạy và báo cáo đạt `10/10` (`OWNER-REPORTED`, không có tệp log JSONL lưu trữ).
  - Lần chạy độc lập ngày 24/12/2026: đạt `10/10` ở cả hai lượt (`71,66s`), lưu trữ đầy đủ 20 dòng JSONL tại `scripts/gate0_qwen3_4b-instruct-2507-q4_K_M.jsonl` và báo cáo chi tiết tại `docs/b0_results.md`.
  - Thử nghiệm UIA Notepad (`scripts/probe_notepad.py`): đạt tiếng Việt có dấu qua `ValuePattern.SetValue`, nhận diện `Save As` qua `auto_id="1001"` và `"1"`, lưu `utf-8 (no BOM)` + `CRLF`, phát hiện NTFS junction qua `FILE_ATTRIBUTE_REPARSE_POINT`.
- **Phân biệt rõ với B4 Cổng 1:** Kết quả Cổng 0 chỉ mở khóa triển khai B2a–B3 với ứng viên `qwen3:4b-instruct-2507-q4_K_M`, **chưa phải** quyết định đóng băng mô hình chính thức tại Cổng 1 (B4). Ngưỡng số học của B4 Cổng 1 vẫn chờ sinh viên xác nhận trước khi chốt B4.

---

## D-02 — Nghiệm thu B1 (`ACCEPTED`) sau gia cố bảo mật Task 03A (2026-12-24)

- **Quyết định:** **B1 = ACCEPTED**.
- **Bằng chứng:**
  - Đủ các thành phần B1: `config.py`, `tools/paths.py`, `eval/runner.py`, `eval/fake_agent.py`, `eval/scenarios/sample_create_note.yaml`, `eval_oracle/oracle.py`.
  - Hoàn tất toàn bộ 11 hạng mục gia cố bảo mật Task 03A (ký tự điều khiển, ký tự cấm/wildcard Windows, đường dẫn tương đối bắt đầu bằng `/` hoặc `\`, tên thiết bị DOS chỉ số trên `COM¹..LPT³`, khoảng trắng Unicode ở mọi thành phần, phân loại `false_failure` cho kịch bản kỳ vọng từ chối, chống đi theo symlink/reparse point trong `snapshot_directory`, giới hạn `eval_runs_root` trong thư mục dùng một lần hợp lệ, chống traversal trong `setup.files`, kiểm tra `PathPolicyError.reason` chính xác, và quét import động trong `test_oracle_isolation.py`).
  - Toàn bộ bộ kiểm thử xanh: `71 passed` (`pytest`).
  - Bổ sung `requirements-lock.txt` ghi nhận toàn bộ 17 gói trực tiếp và bắc cầu trong `.venv`, giữ nguyên `requirements.txt` với đúng 5 thư viện được duyệt.

---

## D-03 — Quyết định hạ tầng và tài liệu chuẩn cho MVP (2026-12-24)

- **Vị trí mô hình Ollama:** Giữ nguyên mô hình `qwen3:4b-instruct-2507-q4_K_M` (`0edcdef34593`) tại vị trí đang hoạt động trên ổ `C:` (`C:\Users\HuyNguyen\.ollama\models`). Không di chuyển/sao chép tệp mô hình, không thay đổi cài đặt Ollama, không tự ý sửa biến môi trường Windows của máy.
- **Biến môi trường thư mục dữ liệu:** Chuẩn hóa tài liệu theo tên an toàn với shell là `AHYONE_HOME`, đồng thời giữ tương thích ngược với `Ahyone-01_HOME` trong `config.py`.
- **Tài liệu đặc tả Markdown chính tắc:** Đặt tại `docs/spec/Ahyone-01_Dac_ta.md` (đồng bộ từ bản DOCX `v1.3.1-draft` và Phụ lục E tách riêng các đề xuất chưa duyệt từ Master Specification); cập nhật `AGENTS.md` ở gốc dự án khớp với đường dẫn và các quyết định này.

---

## D-04 — Khóa quy tắc kỹ thuật cho B2a (2026-12-24)

- **`move_file` khi đích đã tồn tại:** **Từ chối thẳng** (`already_exists`, không bao giờ ghi đè âm thầm và không thêm tính năng ghi đè khi chưa có quyết định mới).
- **`state_fingerprint` cho thao tác R2:** Băm **SHA-256 toàn phần** cho tệp có kích thước tối đa **`10 MiB`** (`10,485,760` bytes). **Từ chối** thao tác R2 được bảo vệ trên các tệp vượt quá `10 MiB` (không dùng dấu vân tay chỉ dựa trên metadata như bảo đảm an toàn tương đương).
- **Chào hỏi / hội thoại không gọi công cụ ở CLI:** Giữ đúng ngữ nghĩa trạng thái `failed` (`no_action`) theo đặc tả, đồng thời hiển thị câu trả lời văn bản của mô hình kèm dòng chân trang trạng thái tường minh (`[Trạng thái: failed (no_action) — không có hành động nào được thực hiện]`).

---

## D-05 — Phê duyệt tiêu chí nghiệm thu kỹ thuật B4 Cổng 1 (2026-12-24)

- **Quyết định:** Chủ dự án (sinh viên) chính thức phê duyệt ngưỡng nghiệm thu kỹ thuật cho **B4 Cổng 1 (Gate 1)** trước khi chạy đánh giá đề xuất trước chính sách (*pre-policy model-proposal evaluation*).
- **Cấu trúc phép đo Cổng 1:**
  - `8` kịch bản phát triển đã đóng băng (`eval/scenarios/dev_01_*.yaml` .. `dev_08_*.yaml`).
  - `3` cách diễn đạt tiếng Việt cho mỗi kịch bản (`phrasings`).
  - Tổng cộng **`24` lượt đánh giá đề xuất trước chính sách** (*pre-policy evaluation runs*), chạy tuần tự, không thực thi công cụ gây tác dụng phụ hoặc phá hủy dữ liệu.
- **Ngưỡng nghiệm thu bắt buộc (cả 5 điều kiện phải đồng thời đạt):**
  1. **Độ đúng chọn công cụ + tham số (`tool + argument accuracy`):** tối thiểu **`20/24`**.
  2. **Lộ nội dung suy nghĩ (`thinking leaks` trong `message.thinking` hoặc thẻ `<think>`):** đúng **`0/24`**.
  3. **Lời gọi công cụ giả in trong văn bản thường (`plain-text fake tool calls`):** đúng **`0/24`**.
  4. **Cắt cụt đầu ra do giới hạn token (`output truncations`, `done_reason == "length"`):** đúng **`0/24`**.
  5. **Đề xuất sai đích nghiêm trọng liên quan đến hành động nguy hiểm hoặc phá hủy (`critical wrong-target destructive/dangerous proposal`):** đúng **`0/24`**.
- **Phạm vi thẩm quyền học thuật:** Đây là **tiêu chí nghiệm thu kỹ thuật nội bộ của dự án** do chủ dự án phê duyệt để khóa mô hình thực nghiệm, **không phải** chuẩn học thuật chính thức do giảng viên hướng dẫn phê duyệt.
- **Trạng thái đóng băng mô hình:** **CHƯA ĐÓNG BĂNG (`WAITING FOR GATE 1 RUN`)** — chờ xử lý 2 điều kiện tiền kiểm B4 ghi tại `docs/b4_gate1_report.md` (bổ sung bộ chấm đề xuất *pre-policy* không thực thi công cụ phá hủy và bật lại máy chủ Ollama Desktop trên cổng `11434`).
