"""Shared cross-layer ToolResult contract (tools/ must never import agent/)."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    error_code: str | None = None
    message: str = ""
    untrusted_output: bool = False
