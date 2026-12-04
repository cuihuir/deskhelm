"""Set and verify launch permissions on the managed Codex TUI channel."""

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
    native_defaults: bool = False
    legacy_sandbox: bool = False

    @property
    def approval_policy(self) -> str:
        return "never" if self.sandbox == "danger-full-access" else "on-request"

    def thread_start(self, params: dict[str, Any]) -> dict[str, Any]:
        profile, _ = _PROFILES[self.sandbox]
        overrides = {**params, "permissions": profile, "approvalPolicy": self.approval_policy}
        if not self.native_defaults:
            overrides["approvalsReviewer"] = "user"
        if self.legacy_sandbox:
            overrides.pop("permissions")
            overrides["sandbox"] = self.sandbox
        else:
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
            and result.get("approvalPolicy") == self.approval_policy
            and (self.native_defaults or (
                result.get("runtimeWorkspaceRoots") == [str(self.cwd)]
                and result.get("approvalsReviewer") == "user"
            ))
        )

    def changes_policy(self, params: dict[str, Any]) -> bool:
        profile, sandbox = _PROFILES[self.sandbox]
        return (
            params.get("approvalPolicy") not in (None, self.approval_policy)
            or params.get("permissions") not in (None, profile)
            or params.get("sandboxPolicy") not in (None, sandbox)
        )
