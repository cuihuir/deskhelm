"""Launch permissions for a managed Codex 0.172 or newer TUI."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


_PROFILES = {
    "read-only": (":read-only", {"type": "readOnly", "networkAccess": False}),
    "workspace-write": (":workspace", {
        "type": "workspaceWrite", "writableRoots": [], "networkAccess": False,
        "excludeTmpdirEnvVar": False, "excludeSlashTmp": False,
    }),
    "danger-full-access": (":danger-full-access", {"type": "dangerFullAccess"}),
}


@dataclass(frozen=True, slots=True)
class CodexLaunchPermissions:
    cwd: Path
    sandbox: str

    @property
    def approval_policy(self) -> str:
        return "never" if self.sandbox == "danger-full-access" else "on-request"

    def thread_start(self, params: dict[str, Any]) -> dict[str, Any]:
        profile, _ = _PROFILES[self.sandbox]
        overrides = {**params, "permissions": profile, "approvalPolicy": self.approval_policy,
                     "approvalsReviewer": "user"}
        overrides.pop("sandbox", None)
        return overrides

    def matches(self, result: dict[str, Any]) -> bool:
        profile, sandbox = _PROFILES[self.sandbox]
        reported_profile = result.get("activePermissionProfile")
        # Codex can project an unrepresentable custom profile as workspaceWrite.
        # Require its built-in profile ID before trusting that projection.
        if reported_profile is None:
            if "activePermissionProfile" not in result or self.sandbox == "workspace-write":
                return False
        elif reported_profile != {"id": profile, "extends": None}:
            return False
        reported_sandbox = result.get("sandbox")
        if reported_sandbox != sandbox:
            return False
        if any(reported_sandbox[key] is not value for key, value in sandbox.items() if type(value) is bool):
            return False
        return (
            result.get("cwd") == str(self.cwd)
            and result.get("runtimeWorkspaceRoots") == [str(self.cwd)]
            and result.get("approvalPolicy") == self.approval_policy
            and result.get("approvalsReviewer") == "user"
        )
