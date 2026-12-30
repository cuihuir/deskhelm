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


ACCESS_SANDBOX = {"read-only": "read-only", "workspace": "workspace-write", "full": "danger-full-access"}

def access_params(thread_id: str, mode: str) -> dict[str, str]:
    return {"threadId": thread_id, "permissions": _PROFILES[ACCESS_SANDBOX[mode]][0],
            "approvalPolicy": "never" if mode == "full" else "on-request", "approvalsReviewer": "user"}


def access_result(mode: str) -> dict[str, Any]:
    """What a selection reports while it has this access."""
    profile, sandbox = _PROFILES[ACCESS_SANDBOX[mode]]
    return {"sandbox": sandbox, "activePermissionProfile": {"id": profile, "extends": None},
            "approvalPolicy": access_params("", mode)["approvalPolicy"], "approvalsReviewer": "user"}

def reported_access(settings: dict[str, Any], *, initial: bool = False) -> str:
    sandbox = settings.get("sandbox" if initial else "sandboxPolicy")
    for mode, name in ACCESS_SANDBOX.items():
        profile, expected = _PROFILES[name]
        # The desktop app sets a bare sandbox, which has no profile. Read-only and full access
        # say everything themselves; a workspace may stand for a custom profile.
        named = settings.get("activePermissionProfile", {})
        if ((named == {"id": profile, "extends": None} or (named is None and mode != "workspace"))
                # Nobody reviews what needs no approval.
                and (mode == "full" or settings.get("approvalsReviewer") == "user")
                and settings.get("approvalPolicy") == access_params("", mode)["approvalPolicy"]
                and sandbox == expected
                and all(sandbox[k] is v for k, v in expected.items() if type(v) is bool)):
            return mode
    return ""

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
