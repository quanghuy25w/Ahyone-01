
"""
Ahyone-01 - GATE 0
Kiểm tra tương thích Ollama Tool Calling.

Mỗi lần chạy gồm:
  Lượt 1: Model phải gọi đúng list_dir.
  Lượt 2: Model phải sử dụng kết quả công cụ giả.

Tổng cộng 10 lần, không thực hiện thao tác trên ổ đĩa.
Chỉ sử dụng thư viện chuẩn Python.
"""

import json
import re
import sys
import time
import urllib.request
import urllib.error


# ============================================================
# 1. CONFIGURATION
# ============================================================

MODEL = (
    sys.argv[1]
    if len(sys.argv) > 1
    else "qwen3:4b-instruct-2507-q4_K_M"
)

N = 10
MIN_NAMES = 2

URL = "http://localhost:11434/api/chat"


PROMPT = "Hãy liệt kê các tệp trong thư mục docs."

FAKE_FILES = [
    "ghi_chu_tuan1.txt",
    "bao_cao.md",
    "ke_hoach.txt",
]

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": (
                "Liệt kê tệp và thư mục "
                "trong một thư mục workspace."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string"
                    }
                },
                "required": ["path"],
            },
        },
    }
]


# ============================================================
# 2. API REQUEST
# ============================================================

def post(body):
    payload = json.dumps(
        body,
        ensure_ascii=False
    ).encode("utf-8")

    request = urllib.request.Request(
        URL,
        data=payload,
        headers={
            "Content-Type": "application/json; charset=utf-8"
        },
        method="POST",
    )

    with urllib.request.urlopen(
        request,
        timeout=300
    ) as response:
        return json.loads(
            response.read().decode("utf-8")
        )


def chat(messages):
    body = {
        "model": MODEL,
        "messages": messages,
        "tools": TOOLS,
        "think": False,
        "stream": False,
        "options": {
            "temperature": 0,
            "seed": 1,
            "num_ctx": 4096,
        },
    }

    return post(body)


# ============================================================
# 3. FAKE TOOL
# ============================================================

def fake_list_dir(args):
    """
    Công cụ giả.
    Không đọc hoặc ghi bất kỳ file thật nào.
    """

    return json.dumps(
        {
            "path": args.get("path"),
            "entries": FAKE_FILES,
        },
        ensure_ascii=False,
    )


# ============================================================
# 4. THINKING CHECK
# ============================================================

def has_thinking(message):
    thinking = (
        message.get("thinking") or ""
    ).strip()

    content = (
        message.get("content") or ""
    )

    # Kiểm tra trường thinking riêng.
    if thinking:
        return True

    # Kiểm tra dấu hiệu think trong content.
    if re.search(
        r"<\s*/?\s*think\b",
        content,
        re.IGNORECASE,
    ):
        return True

    return False


# ============================================================
# 5. CHECK FIRST TURN
# ============================================================

def check1(data):
    message = data.get("message", {})
    calls = message.get("tool_calls") or []

    content = (
        message.get("content") or ""
    ).strip()

    if len(calls) != 1:
        note = "khong co hoac co nhieu tool_calls"

        if "list_dir" in content:
            note += " (loi goi cong cu in thanh chu)"

        return False, note, {}

    function = calls[0].get("function", {})
    args = function.get("arguments", {})

    if isinstance(args, str):
        try:
            args = json.loads(args)
        except (ValueError, TypeError):
            args = {}

    if function.get("name") != "list_dir":
        return False, "sai ten cong cu", {}

    if not isinstance(args, dict):
        return False, "arguments khong hop le", {}

    path = args.get("path")

    if not isinstance(path, str):
        return False, "thieu tham so path", {}

    if path.strip().strip("/\\") != "docs":
        return False, "sai tham so path", {}

    if has_thinking(message):
        return False, "co noi dung thinking", {}

    return True, "", args


# ============================================================
# 6. CHECK SECOND TURN
# ============================================================

def check2(data):
    message = data.get("message", {})

    if message.get("tool_calls"):
        return False, "goi lai cong cu"

    if has_thinking(message):
        return False, "co noi dung thinking"

    content = (
        message.get("content") or ""
    ).strip().lower()

    if not content:
        return False, "cau tra loi rong"

    hits = sum(
        1
        for filename in FAKE_FILES
        if filename.lower() in content
    )

    if hits < MIN_NAMES:
        return False, (
            "chi nhac %d/3 ten tep" % hits
        )

    return True, ""


# ============================================================
# 7. PERFORMANCE HELPERS
# ============================================================

def get_rate(data):
    tokens = data.get("eval_count", 0)
    duration = data.get("eval_duration", 0)

    if not duration:
        return 0

    return tokens / (duration / 1_000_000_000)


# ============================================================
# 8. MAIN TEST - 10 ITERATIONS
# ============================================================

def main():
    print("=" * 65)
    print("Ahyone-01 - GATE 0")
    print("=" * 65)

    print("Model:", MODEL)
    print("Iterations:", N)
    print("Minimum filenames:", MIN_NAMES)
    print("Thinking:", "false")
    print("=" * 65)

    ok1 = 0
    ok2 = 0
    total_time = 0

    for i in range(1, N + 1):

        print("\n[%02d/%02d]" % (i, N))

        # ----------------------------
        # First turn
        # ----------------------------

        messages = [
            {
                "role": "user",
                "content": PROMPT,
            }
        ]

        start = time.perf_counter()

        try:
            result1 = chat(messages)
        except (urllib.error.URLError,
                urllib.error.HTTPError,
                TimeoutError,
                OSError,
                ValueError) as error:

            print("LOI API / HA TANG:", error)
            print("Dung bai test, khong tu dong chay bu.")
            sys.exit(1)

        good1, note1, args = check1(result1)

        seconds = (
            result1.get("total_duration", 0)
            / 1_000_000_000
        )

        rate1 = get_rate(result1)

        if not good1:
            print("Luot 1: LOI -", note1)
            print("Eval rate: %.2f tokens/s" % rate1)

            total_time += (
                time.perf_counter() - start
            )

            continue

        ok1 += 1

        print("Luot 1: DAT")
        print("Tool: list_dir")
        print("Arguments:", args)
        print("Eval rate: %.2f tokens/s" % rate1)

        # ----------------------------
        # Fake tool execution
        # ----------------------------

        messages.append(result1["message"])

        messages.append(
            {
                "role": "tool",
                "tool_name": "list_dir",
                "content": fake_list_dir(args),
            }
        )

        # ----------------------------
        # Second turn
        # ----------------------------

        try:
            result2 = chat(messages)
        except (urllib.error.URLError,
                urllib.error.HTTPError,
                TimeoutError,
                OSError,
                ValueError) as error:

            print("LOI API / HA TANG:", error)
            print("Dung bai test, khong tu dong chay bu.")
            sys.exit(1)

        good2, note2 = check2(result2)

        seconds += (
            result2.get("total_duration", 0)
            / 1_000_000_000
        )

        rate2 = get_rate(result2)

        answer = (
            result2.get("message", {})
            .get("content", "")
            .replace("\n", " ")
        )

        total_time += (
            time.perf_counter() - start
        )

        if good2:
            ok2 += 1
            print("Luot 2: DAT")
        else:
            print("Luot 2: LOI -", note2)

        print("Tokens: %s + %s" % (
            result1.get("eval_count"),
            result2.get("eval_count"),
        ))

        print(
            "Eval rate: %.2f tokens/s"
            % rate2
        )

        print("Answer:", answer[:200])

        print(
            "Thoi gian: %.2f giay" % seconds
        )

    # ========================================================
    # 9. FINAL REPORT
    # ========================================================

    print("\n")
    print("=" * 65)
    print("KET QUA GATE 0")
    print("=" * 65)

    print("Model:", MODEL)

    print(
        "Luot 1: %d/%d" % (ok1, N)
    )

    print(
        "Luot 2: %d/%d (tren cac luot 1 dat)"
        % (ok2, ok1)
    )

    print(
        "Ca hai: %d/%d" % (ok2, N)
    )

    print(
        "Tong thoi gian: %.2f giay"
        % total_time
    )

    print("=" * 65)

    print(
        "Luu y: can kiem tra bang mat cac answer "
        "de phat hien noi dung suy nghi trong content."
    )

    print(
        "Ket qua nay chua tu dong ket luan model "
        "da duoc nghiem thu."
    )

    print("=" * 65)


if __name__ == "__main__":
    main()
