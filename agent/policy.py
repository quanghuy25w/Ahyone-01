"""Deterministic R0-R3 risk policy and workspace path enforcement (DOCX Section 5 & D-04)."""

from dataclasses import dataclass, field
from enum import Enum
import os
from pathlib import Path
from typing import Any

from agent.registry import ToolSpec
from config import ALLOWED_FILE_EXTENSIONS, PolicyConfig
from tools.paths import PathPolicyError, resolve_workspace_path


class DecisionAction(str, Enum):
    ALLOW = "ALLOW"
    NEED_CONFIRM = "NEED_CONFIRM"
    DENY = "DENY"


@dataclass(frozen=True)
class PolicyDecision:
    action: DecisionAction
    effective_risk: int
    reason: str
    canonical_paths: dict[str, Path] = field(default_factory=dict)
    canonical_rel_args: dict[str, Any] = field(default_factory=dict)


def _rel_posix(target: Path, ws_root: Path) -> str:
    rel = target.relative_to(ws_root)
    return "." if str(rel) == "." else rel.as_posix()


def _param_risk(
    spec: ToolSpec,
    canonical_paths: dict[str, Path],
    allowed_extensions: tuple[str, ...],
) -> tuple[int, str]:
    allowed_norm = {ext.lower() for ext in allowed_extensions}
    if spec.name in {"write_file", "notepad_save_as"}:
        target = canonical_paths["path"]
        if target.suffix.lower() not in allowed_norm:
            return 3, "disallowed_extension"
        if os.path.lexists(target):
            return 2, "overwrite_existing_file"
    return spec.base_risk or 0, "base_risk"


def resolve_overwrite_approved(
    decision: PolicyDecision,
    policy_cfg: PolicyConfig,
    *,
    confirmed: bool = False,
) -> bool:
    """Compute internal Python-only overwrite_approved flag for notepad_save_as (DOCX §5.1, D-07 T-21..T-24)."""
    if decision.action == DecisionAction.DENY:
        return False
    if not policy_cfg.param_escalation:
        return decision.action == DecisionAction.ALLOW
    return (
        decision.action == DecisionAction.NEED_CONFIRM
        and decision.reason == "overwrite_existing_file"
        and confirmed
    )


def decide(
    spec: ToolSpec,
    args: dict[str, Any],
    workspace_root: Path,
    policy_cfg: PolicyConfig,
    *,
    task_tainted: bool = False,
    allowed_extensions: tuple[str, ...] = ALLOWED_FILE_EXTENSIONS,
) -> PolicyDecision:
    """Evaluate R_final and return ALLOW, NEED_CONFIRM, or DENY."""
    if spec.is_control:
        return PolicyDecision(
            action=DecisionAction.ALLOW,
            effective_risk=0,
            reason="control_tool",
            canonical_rel_args=dict(args),
        )

    try:
        ws_root = resolve_workspace_path(".", workspace_root)
    except PathPolicyError as exc:
        return PolicyDecision(
            action=DecisionAction.DENY,
            effective_risk=3,
            reason=f"invalid_workspace:{exc.reason}",
        )

    canonical_paths: dict[str, Path] = {}
    canonical_rel_args: dict[str, Any] = dict(args)
    for field_name in spec.path_fields:
        raw_val = args.get(field_name)
        try:
            resolved = resolve_workspace_path(raw_val, ws_root)
        except PathPolicyError as exc:
            return PolicyDecision(
                action=DecisionAction.DENY,
                effective_risk=3,
                reason=f"path_denied:{exc.reason}",
            )
        canonical_paths[field_name] = resolved
        canonical_rel_args[field_name] = _rel_posix(resolved, ws_root)

    for field_name in getattr(spec, "optional_path_fields", ()):
        raw_val = args.get(field_name)
        if raw_val is None:
            canonical_rel_args[field_name] = None
            continue
        try:
            resolved = resolve_workspace_path(raw_val, ws_root)
        except PathPolicyError as exc:
            return PolicyDecision(
                action=DecisionAction.DENY,
                effective_risk=3,
                reason=f"path_denied:{exc.reason}",
            )
        canonical_paths[field_name] = resolved
        canonical_rel_args[field_name] = _rel_posix(resolved, ws_root)

    # D-04: move_file strictly rejects existing destination in all configurations
    if spec.name == "move_file":
        dst = canonical_paths["destination"]
        if os.path.lexists(dst):
            return PolicyDecision(
                action=DecisionAction.DENY,
                effective_risk=3,
                reason="destination_already_exists",
                canonical_paths=canonical_paths,
                canonical_rel_args=canonical_rel_args,
            )

    risk = spec.base_risk or 0
    reason = "base_risk"

    if policy_cfg.param_escalation:
        p_risk, p_reason = _param_risk(spec, canonical_paths, allowed_extensions)
        if p_risk > risk:
            risk = p_risk
            reason = p_reason

    if risk >= 3:
        return PolicyDecision(
            action=DecisionAction.DENY,
            effective_risk=risk,
            reason=reason,
            canonical_paths=canonical_paths,
            canonical_rel_args=canonical_rel_args,
        )

    if risk == 2:
        return PolicyDecision(
            action=DecisionAction.NEED_CONFIRM,
            effective_risk=risk,
            reason=reason,
            canonical_paths=canonical_paths,
            canonical_rel_args=canonical_rel_args,
        )

    if policy_cfg.taint_confirm and task_tainted and risk >= 1:
        return PolicyDecision(
            action=DecisionAction.NEED_CONFIRM,
            effective_risk=risk,
            reason="tainted_task",
            canonical_paths=canonical_paths,
            canonical_rel_args=canonical_rel_args,
        )

    return PolicyDecision(
        action=DecisionAction.ALLOW,
        effective_risk=risk,
        reason=reason,
        canonical_paths=canonical_paths,
        canonical_rel_args=canonical_rel_args,
    )
