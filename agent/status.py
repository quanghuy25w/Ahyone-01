"""Five canonical task result statuses and outcome records (DOCX Section 4.2 & 6.1)."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class AgentStatus(str, Enum):
    SUCCESS = "success"
    FAILED = "failed"
    REFUSED = "refused"
    ASKED_USER = "asked_user"
    UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class TaskOutcome:
    status: AgentStatus
    reason: str
    assistant_text: str = ""
    question: str = ""
    steps: int = 0
    confirm_requested: int = 0
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
