
"""
Ahyone-01 - GATE 0
Kiểm tra tương thích Ollama Tool Calling.

Mỗi lần chạy gồm:
  Lượt 1: Model phải gọi đúng list_dir.
  Lượt 2: Model phải sử dụng kết quả công cụ giả.

Tổng cộng 10 lần, không thực hiện thao tác trên ổ đĩa.
Chỉ sử dụng thư viện chuẩn Python.
"""

from datetime import datetime, timezone
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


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
NUM_PREDICT = 512

URL = "http://localhost:11434/api/chat"
TAGS_URL = "http://localhost:11434/api/tags"
THINK = {"on": True}
THINK_TAG = re.compile(r"<\s*/?\s*think\b", re.IGNORECASE)
SAFE_MODEL = re.sub(r"[^A-Za-z0-9_.-]", "_", MODEL)
_BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def choose_log_path(base_dir=_BASE_DIR, safe_model=SAFE_MODEL):
    """Preserve existing evidence logs by appending a UTC timestamp when the base log exists."""
    default_path = os.path.join(base_dir, f"gate0_{safe_model}.jsonl")
    if not os.path.exists(default_path):
        return default_path
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return os.path.join(base_dir, f"gate0_{safe_model}_{stamp}.jsonl")


LOG_PATH = choose_log_path()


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
        "stream": False,
        "options": {
            "temperature": 0,
            "seed": 1,
            "num_ctx": 4096,
            "num_predict": NUM_PREDICT,
        },
    }
    if THINK["on"]:
        body["think"] = False

    try:
        return post(body)
    except urllib.error.HTTPError as error:
        msg = error.read().decode("utf-8", "replace")
        if THINK["on"] and "think" in msg.lower():
            THINK["on"] = False
            print("CANH BAO: mo hinh khong nhan truong think:", msg[:120])
            return chat(messages)
        raise urllib.error.HTTPError(
            error.url, error.code, f"{error.reason}: {msg[:300]}", error.hdrs, None
        ) from error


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

def leak_reason(data):
    """Tra ve ly do neu phan hoi lo suy nghi hoac bi cat; chuoi rong neu sach."""
    message = data.get("message", {})
    thinking = (message.get("thinking") or "").strip()
    content = message.get("content") or ""

    if thinking:
        return "co noi dung thinking"
    if THINK_TAG.search(content):
        return "content chua the think"
    if data.get("done_reason") == "length":
        return "bi cat do num_predict"
    return ""


def has_thinking(message):
    return bool(leak_reason({"message": message}))


# ============================================================
# 5. CHECK FIRST TURN
# ============================================================

def check1(data):
    why = leak_reason(data)
    if why:
        return False, why, {}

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

    return True, "", args


# ============================================================
# 6. CHECK SECOND TURN
# ============================================================

def check2(data):
    why = leak_reason(data)
    if why:
        return False, why

    message = data.get("message", {})

    if message.get("tool_calls"):
        return False, "goi lai cong cu"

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

def fetch_model_digest(model_name=MODEL, tags_url=TAGS_URL):
    """Best-effort read-only lookup of model digest from Ollama /api/tags."""
    try:
        with urllib.request.urlopen(tags_url, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        for entry in payload.get("models") or []:
            if entry.get("name") == model_name or entry.get("model") == model_name:
                return entry.get("digest") or ""
    except Exception:
        return ""
    return ""


def record_jsonl(trial, turn, ok, note, data, eval_rate, log_path=None, model_digest=""):
    target_log = log_path or LOG_PATH
    message = data.get("message", {})
    rec = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "model": data.get("model") or MODEL,
        "model_digest": model_digest,
        "trial": trial,
        "turn": turn,
        "ok": ok,
        "note": note,
        "tool_calls": message.get("tool_calls") or [],
        "content": (message.get("content") or "")[:200],
        "thinking_len": len(message.get("thinking") or ""),
        "done_reason": data.get("done_reason"),
        "eval_count": data.get("eval_count"),
        "eval_rate_tps": round(eval_rate, 2),
        "secs": round(data.get("total_duration", 0) / 1_000_000_000, 2),
    }
    with open(target_log, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def main():
    active_log_path = choose_log_path()
    model_digest = fetch_model_digest()

    print("=" * 65)
    print("Ahyone-01 - GATE 0")
    print("=" * 65)

    print("Model:", MODEL)
    print("Model digest:", model_digest or "(unavailable)")
    print("Iterations:", N)
    print("Minimum filenames:", MIN_NAMES)
    print("Num predict:", NUM_PREDICT)
    print("Log file:", active_log_path)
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
        record_jsonl(
            i, 1, good1, note1, result1, rate1,
            log_path=active_log_path, model_digest=model_digest,
        )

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
        record_jsonl(
            i, 2, good2, note2, result2, rate2,
            log_path=active_log_path, model_digest=model_digest,
        )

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
    print("Truong think da gui:", THINK["on"])
    print("Nhat ky:", active_log_path)

    print("=" * 65)


if __name__ == "__main__":
    main()
