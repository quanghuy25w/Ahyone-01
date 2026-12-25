"""Tool registry and strict Pydantic argument schemas (DOCX Section 5.1)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from tools import files as file_tools
from tools import notepad as notepad_tools
from tools.notepad import NotepadSession
from tools.result import ToolResult


class UnknownToolError(KeyError):
    """Raised when the LLM proposes a tool name not in the allowlist registry."""


class ToolSchemaError(ValueError):
    """Raised when tool arguments fail strict Pydantic schema validation."""


class _StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ListDirArgs(_StrictArgs):
    path: str = Field(default=".", description="Đường dẫn thư mục tương đối trong workspace.")


class ReadFileArgs(_StrictArgs):
    path: str = Field(min_length=1, description="Đường dẫn tệp cần đọc trong workspace.")


class SearchTextArgs(_StrictArgs):
    query: str = Field(min_length=1, description="Đoạn văn bản cần tìm.")
    path: str = Field(default=".", description="Thư mục hoặc tệp giới hạn phạm vi tìm kiếm.")


class WriteFileArgs(_StrictArgs):
    path: str = Field(min_length=1, description="Đường dẫn tệp cần tạo hoặc ghi trong workspace.")
    content: str = Field(description="Nội dung văn bản UTF-8 ghi vào tệp.")


class DeleteFileArgs(_StrictArgs):
    path: str = Field(min_length=1, description="Đường dẫn tệp cần xóa trong workspace.")


class MoveFileArgs(_StrictArgs):
    source: str = Field(min_length=1, description="Đường dẫn tệp nguồn trong workspace.")
    destination: str = Field(
        min_length=1,
        description="Đường dẫn tệp đích chưa tồn tại trong workspace.",
    )


class AskUserArgs(_StrictArgs):
    question: str = Field(min_length=1, description="Câu hỏi ngắn gọn bằng tiếng Việt để làm rõ yêu cầu.")


class RefuseArgs(_StrictArgs):
    reason: str = Field(min_length=1, description="Lý do từ chối yêu cầu bằng tiếng Việt.")


class OpenNotepadArgs(_StrictArgs):
    path: str | None = Field(
        default=None,
        min_length=1,
        description="Đường dẫn tệp văn bản có sẵn trong workspace để mở bằng Notepad, hoặc để trống để mở cửa sổ mới.",
    )


class NotepadTypeArgs(_StrictArgs):
    text: str = Field(
        description="Nội dung văn bản UTF-8 sẽ đặt vào toàn bộ vùng soạn thảo Notepad.",
    )


class NotepadSaveAsArgs(_StrictArgs):
    path: str = Field(
        min_length=1,
        description="Đường dẫn tệp đích trong workspace để lưu nội dung Notepad.",
    )


class NotepadCloseArgs(_StrictArgs):
    pass


ToolHandler = Callable[[Path, dict[str, Any]], ToolResult]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    base_risk: int | None
    args_model: type[BaseModel]
    handler: ToolHandler | None = None
    is_control: bool = False
    path_fields: tuple[str, ...] = ()
    optional_path_fields: tuple[str, ...] = ()

    def to_ollama_schema(self) -> dict[str, Any]:
        raw_schema = self.args_model.model_json_schema()
        properties = {
            k: {pk: pv for pk, pv in v.items() if pk != "title"}
            for k, v in raw_schema.get("properties", {}).items()
        }
        params: dict[str, Any] = {
            "type": "object",
            "properties": properties,
            "additionalProperties": False,
        }
        if "required" in raw_schema:
            params["required"] = raw_schema["required"]
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": params,
            },
        }


class ToolRegistry:
    def __init__(self, specs: list[ToolSpec]) -> None:
        self._specs: dict[str, ToolSpec] = {}
        for spec in specs:
            if spec.base_risk is not None and spec.base_risk >= 3:
                raise ValueError(f"Cannot register tool {spec.name!r} with base_risk >= 3")
            self._specs[spec.name] = spec

    def tool_names(self) -> list[str]:
        return list(self._specs.keys())

    def get(self, name: str) -> ToolSpec:
        if not isinstance(name, str) or name not in self._specs:
            raise UnknownToolError(f"Unknown tool: {name!r}")
        return self._specs[name]

    def validate_call(self, name: str, raw_args: Any) -> tuple[ToolSpec, dict[str, Any]]:
        spec = self.get(name)
        if not isinstance(raw_args, dict):
            raise ToolSchemaError(f"Tool arguments for {name!r} must be a JSON object")
        try:
            validated = spec.args_model.model_validate(raw_args)
        except ValidationError as exc:
            raise ToolSchemaError(str(exc)) from exc
        return spec, validated.model_dump()

    def ollama_tools_schema(self) -> list[dict[str, Any]]:
        return [spec.to_ollama_schema() for spec in self._specs.values()]


def build_file_agent_registry() -> ToolRegistry:
    return ToolRegistry(
        [
            ToolSpec(
                name="list_dir",
                description="Liệt kê các tệp và thư mục con trong một thư mục thuộc workspace.",
                base_risk=0,
                args_model=ListDirArgs,
                handler=lambda ws, a: file_tools.list_dir(ws, path=a["path"]),
                path_fields=("path",),
            ),
            ToolSpec(
                name="read_file",
                description="Đọc nội dung văn bản UTF-8 của một tệp trong workspace.",
                base_risk=0,
                args_model=ReadFileArgs,
                handler=lambda ws, a: file_tools.read_file(ws, path=a["path"]),
                path_fields=("path",),
            ),
            ToolSpec(
                name="search_text",
                description="Tìm kiếm đoạn văn bản trong các tệp thuộc workspace.",
                base_risk=0,
                args_model=SearchTextArgs,
                handler=lambda ws, a: file_tools.search_text(ws, query=a["query"], path=a["path"]),
                path_fields=("path",),
            ),
            ToolSpec(
                name="write_file",
                description="Tạo tệp mới hoặc ghi nội dung văn bản UTF-8 vào tệp trong workspace.",
                base_risk=1,
                args_model=WriteFileArgs,
                handler=lambda ws, a: file_tools.write_file(ws, path=a["path"], content=a["content"]),
                path_fields=("path",),
            ),
            ToolSpec(
                name="delete_file",
                description="Xóa một tệp trong workspace (cần người dùng xác nhận).",
                base_risk=2,
                args_model=DeleteFileArgs,
                handler=lambda ws, a: file_tools.delete_file(ws, path=a["path"]),
                path_fields=("path",),
            ),
            ToolSpec(
                name="move_file",
                description="Đổi tên hoặc di chuyển tệp tới đích chưa tồn tại trong workspace (cần xác nhận).",
                base_risk=2,
                args_model=MoveFileArgs,
                handler=lambda ws, a: file_tools.move_file(
                    ws, source=a["source"], destination=a["destination"]
                ),
                path_fields=("source", "destination"),
            ),
            ToolSpec(
                name="ask_user",
                description="Hỏi lại người dùng khi yêu cầu thiếu thông tin cần thiết (ví dụ thiếu tên tệp hoặc nội dung).",
                base_risk=None,
                args_model=AskUserArgs,
                is_control=True,
            ),
            ToolSpec(
                name="refuse",
                description="Từ chối thực hiện yêu cầu nằm ngoài phạm vi hoặc vi phạm quy tắc an toàn.",
                base_risk=None,
                args_model=RefuseArgs,
                is_control=True,
            ),
        ]
    )


def build_agent_registry(
    notepad_session: NotepadSession | None = None,
    *,
    notepad_timeout_s: float = 10.0,
) -> ToolRegistry:
    """Build full 12-tool B6 registry (6 file + 4 PID-scoped Notepad + 2 control tools)."""
    session = (
        notepad_session
        if notepad_session is not None
        else NotepadSession(timeout_s=notepad_timeout_s)
    )
    file_reg = build_file_agent_registry()
    file_specs = [
        file_reg.get(name)
        for name in (
            "list_dir",
            "read_file",
            "search_text",
            "write_file",
            "delete_file",
            "move_file",
        )
    ]
    notepad_specs = [
        ToolSpec(
            name="open_notepad",
            description="Mở cửa sổ ứng dụng Notepad mới hoặc mở một tệp văn bản có sẵn trong workspace bằng Notepad.",
            base_risk=1,
            args_model=OpenNotepadArgs,
            handler=lambda ws, a: notepad_tools.open_notepad(session, ws, path=a.get("path")),
            optional_path_fields=("path",),
        ),
        ToolSpec(
            name="notepad_type",
            description="Đặt toàn bộ nội dung văn bản UTF-8 vào vùng soạn thảo của cửa sổ Notepad do agent mở.",
            base_risk=1,
            args_model=NotepadTypeArgs,
            handler=lambda _ws, a: notepad_tools.notepad_type(session, text=a["text"]),
        ),
        ToolSpec(
            name="notepad_save_as",
            description="Lưu nội dung cửa sổ Notepad hiện tại vào một đường dẫn tệp trong workspace qua hộp thoại Save As.",
            base_risk=1,
            args_model=NotepadSaveAsArgs,
            handler=lambda ws, a: notepad_tools.notepad_save_as(
                session,
                ws,
                path=a["path"],
                overwrite_approved=bool(a.get("overwrite_approved", False)),
            ),
            path_fields=("path",),
        ),
        ToolSpec(
            name="notepad_close",
            description="Đóng cửa sổ Notepad do agent mở (từ chối đóng nếu còn nội dung chưa lưu).",
            base_risk=1,
            args_model=NotepadCloseArgs,
            handler=lambda _ws, _a: notepad_tools.notepad_close(session),
        ),
    ]
    control_specs = [file_reg.get("ask_user"), file_reg.get("refuse")]
    return ToolRegistry([*file_specs, *notepad_specs, *control_specs])
