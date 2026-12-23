# Ahyone-01: quy tắc thường trực cho Antigravity (khớp đặc tả v1.3.1-draft, 22/12/2026)

Đồ án tốt nghiệp: AI Agent **cục bộ** trên Windows (Ollama + Python), giao diện **CLI tiếng Việt**, một sinh viên làm.
**Nguồn sự thật duy nhất:** @docs/spec/Ahyone-01_Dac_ta.md. Nếu file này mâu thuẫn với đặc tả thì đặc tả thắng; hãy dừng lại và báo.
Đọc mục 0.3 trước mọi việc; khi cần đọc thêm mục 4 (kiến trúc), 5 (công cụ, chính sách), 6 (vòng lặp), 7 (xác nhận),
9 (đường dẫn), 12 (LLM), 13 (đánh giá), 14 (cấu trúc), 15 (từng bước B0–B8).

## 1. Nguyên tắc cứng
- LLM chỉ hiểu yêu cầu, chọn công cụ, sinh tham số, đề xuất dữ kiện hồ sơ. **Python quyết định** schema, đường dẫn, mức rủi ro R0–R3,
  xác nhận, thực thi, hậu điều kiện, audit, trạng thái. Văn bản của LLM không bao giờ là bằng chứng hành động đã thành công.
- Năm trạng thái: success, failed, refused, asked_user, uncertain (mục 4.2 và 6.1). `ask_user` và `refuse` khai báo trong
  `agent/registry.py` như công cụ điều khiển không có tác dụng phụ.
- Ba cấu hình A/B/C là ba bộ cờ của **một mã nguồn** (`config.py`).
- **Không tự động retry hành động có tác dụng phụ.**
- Oracle (`eval_oracle/`) không import `agent/`, `tools/`, `eval/`; có test quét import. Không sửa oracle để kết quả đẹp hơn.
- Không chuyển Ahyone-01 thành ứng dụng web hoặc GUI. Không fork hay chép mã từ Mark-LVIII; không đưa mã hay README của nó vào ngữ cảnh.

## 2. Vai trò
- **Sinh viên:** sở hữu thiết kế và đặc tả; quyết định phạm vi, kiến trúc, chuyển bước, nghiệm thu; quyết định tải, xóa, đổi mô hình.
- **Bạn (Antigravity):** đọc đặc tả; lập kế hoạch theo bước được giao; viết mã và test; chạy test; phân tích lỗi; báo cáo bằng chứng.
  Không tự quyết định thay đổi thiết kế quan trọng.

## 3. Mười việc bắt buộc với mỗi bước B0–B8
1. Đọc yêu cầu và tiêu chí nghiệm thu của bước hiện tại (mục 15). 2. Kiểm tra repository (`git status`).
3. Báo cáo kế hoạch và **chờ sinh viên đồng ý**. 4. Liệt kê chính xác file sẽ tạo hoặc sửa. 5. Chỉ sửa file phục vụ bước hiện tại.
6. Viết test tương ứng. 7. Chạy kiểm thử thật. 8. Báo cáo thành công và thất bại, **dán nguyên kết quả lệnh**.
9. Đưa bằng chứng để nghiệm thu. 10. **Dừng và chờ phê duyệt** trước bước tiếp theo.
Không tự chuyển B1→B2a hay B2a→B2b chỉ vì cho rằng đã xong. Chuyển bước khi sinh viên phê duyệt và ghi vào `docs/decisions.md`.

## 4. Cấm nếu chưa có phê duyệt của sinh viên
- Tải thêm mô hình, xóa mô hình, cập nhật hoặc đổi Ollama. **Không chạy `ollama pull`, `ollama rm`, `ollama cp`, không cài lại Ollama.**
- Cài thư viện ngoài danh sách đã duyệt; đổi framework hoặc kiến trúc; thêm tính năng ngoài phạm vi; viết mã cho bước tương lai.
- Bỏ qua test đang thất bại; sửa oracle; đổi kịch bản đánh giá đã đóng băng; đổi ngưỡng nghiệm thu.
- Gặp lỗi hoặc mâu thuẫn: không tự chế phương án vượt đặc tả. Ghi nguyên nhân, đề xuất phương án, chờ sinh viên quyết định
  nếu ảnh hưởng thiết kế, phạm vi hoặc kết quả nghiên cứu.

## 5. Mô hình LLM (chỉ một)
- Ứng viên duy nhất: `qwen3:4b-instruct-2507-q4_K_M`. Trạng thái: **CHƯA TẢI, CHƯA KIỂM CHỨNG** cho đến khi sinh viên báo đã chạy Cổng 0.
- `qwen3:4b` đã thử 22/12/2026: chưa đạt kiểm soát thinking; **chưa kết luận** về tool calling. Không dùng.
- Không tải hay dùng `phi4-mini`, `qwen3.5`, Qwen3-8B hay mô hình khác. Không viết cơ chế tự đổi mô hình.
- Adapter (`agent/llm.py`): `/api/chat` bằng `urllib`; temperature 0, seed cố định, `num_ctx` và `num_predict` đặt tường minh, ghi vào manifest.
  Tool call phải nằm trong `tool_calls`; lời gọi giả trong văn bản là lỗi định dạng. Kiểm tra cả `thinking` và `content`;
  không chấp nhận `<think>`. **Cấm** viết cơ chế che hoặc xóa nội dung suy nghĩ. Không dùng `/no_think`.
- Nếu mô hình không qua Cổng 0: ghi bằng chứng, dừng chốt mô hình, **không tự tải mô hình khác**, báo sinh viên.

## 6. Cấu trúc (phẳng, chốt 22/12/2026) và thư viện
- Gốc `D:\DA\Ahyone-01` (không ghi cứng đường dẫn trong mã; dùng tham số, biến môi trường `Ahyone-01_HOME`, `config.py`). Không `src/Ahyone-01/`.
- `cli.py`, `config.py` ở gốc; `agent/` (llm, registry, loop, policy, approval, status, audit, verify, memory); `tools/` (paths, result, files, notepad;
  `control.py` chỉ khi B5/B6 cần điều khiển giao diện); `eval/`; `eval_oracle/`; `tests/`; `scripts/`; `docs/`; `data/`.
- **Chỉ tạo file khi bước hiện tại cần. Không tạo file rỗng, không tạo cả cây từ đầu.** Không tạo `core/` hay `common/`.
- `tools/` không import `agent/`. Kiểu dùng chung duy nhất: `ToolResult` ở `tools/result.py`.
- Thư viện được duyệt: Pydantic, PyYAML, psutil, pytest, pywinauto (UIA); SQLite và `urllib` của thư viện chuẩn.
  Mỗi thư viện chỉ cài khi bước cần, nêu lý do, chờ đồng ý, rồi ghim phiên bản. Không PyTorch, CUDA Toolkit, ChromaDB, LangChain, `requests`.
- Tính năng **MỞ RỘNG** (mục 19: giọng nói, trình duyệt, tìm web, nhắn tin, đa nền tảng, streaming, đổi mô hình) **chưa được làm** cho đến khi
  sinh viên báo cổng M1 đã qua. Ngoài phạm vi vĩnh viễn: RAG, OCR, VLM, wake word, shell, exec, eval, ứng dụng khác ngoài Notepad.

## 7. Git và nhật ký
- Cuối mỗi ngày chạy `pytest`; ghi nhật ký 5 dòng trong `docs/`; ý mới ghi `docs/ideas.md`, không viết mã. Commit theo mốc sau khi kiểm tra.
- Không ghi bí mật (token, khóa) hay thông tin cá nhân vào mã, log, audit; không đưa dữ liệu workspace thực vào Git.
- Điều chưa kiểm chứng trên máy thì ghi **CHƯA KIỂM CHỨNG**. Mục nhãn DỰ KIẾN, CHỜ CHỐT, MỞ RỘNG không phải quyết định đã chốt: hỏi, đừng tự gộp.

## 8. Lệnh thường dùng (PowerShell, thư mục `D:\DA\Ahyone-01`)
```
.\.venv\Scripts\Activate.ps1
python -m pytest -q
python scripts\gate0.py          # chỉ khi sinh viên cho phép; Ollama phải đang chạy
```

## 9. Giai đoạn hiện tại (sinh viên cập nhật mục này khi chuyển bước)
**B0 (sinh viên đang làm) và B1.**
- B0: sinh viên tự chạy các lệnh cài đặt, tải và xóa mô hình. Bạn chỉ được viết hoặc sửa `scripts/gate0.py`, `scripts/probe_notepad.py`
  khi sinh viên yêu cầu, và chạy chúng khi sinh viên cho phép.
- B1 được làm: `config.py` tối thiểu; `tools/paths.py` kèm `tests/test_paths.py` (các ca bắt buộc ở mục 9 đặc tả, chưa cần LLM);
  khung đánh giá tối thiểu (runner, thư mục dùng một lần, ảnh chụp thư mục, oracle mẫu, agent giả, một kịch bản mẫu)
  và `tests/test_oracle_isolation.py`.
- **Chưa làm:** `agent/llm.py` và agent thật (chờ B0 GO), công cụ Notepad, cấu hình B và C, hồ sơ SQLite, mọi MỞ RỘNG.
