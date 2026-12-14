# ADR 0051: Launch allowlisted projects from the native operator

Date: 2026-12-02

Status: Accepted for the first Android launch flow. Extends ADR 0047–0050.
[ADR 0061](0061-operator-directory-browser.md) extends the launch grants
to browsable roots and the authenticated Web listener.

## Local opt-in

`deskhelm pair` and `deskhelm link` each accept repeatable
`--launch-project ID=/absolute/existing/directory`. Without this flag the
listener offers no launch controls. The local operator designates the project
IDs and directories at listener startup. The paired device sees only those
IDs and the installed vendors among Codex, Claude Code, and Grok. All devices
paired to that listener have this capability while it is enabled. Revocation
and the existing pinned TLS and Host checks apply before dispatch. The desktop
Web listener exposes no launch endpoints.

The listener opens a local Kitty window with the installed DeskHelm host,
selected Bridge socket, approved directory, and fixed vendor arguments. Native
vendor permissions, configuration, and login still apply. Codex uses its
managed read-only sandbox with on-request approvals. Launch supplies no prompt,
voice options, resume ID, remote directory, shell program, arguments, or
environment values. Closing the listener leaves launched terminals alone.

Codex 0.172 defers the rollout of a fresh thread until its first turn or an
explicit name. For paired launches, DeskHelm uses Codex's `thread/name/set`
on the first verified, unnamed, empty native thread started in the TUI.
The title is `DeskHelm · PROJECT_ID`. The vendor saves the empty thread in
its own history, and the adapter confirms its subscription by resuming that
thread. Local sign-in or workspace confirmation stays with the native UI.

## Results and bounds

A launch receives a random host session ID. Codex uses it as the prefix of
its subscription-bound keys, and the listener observes the actual key on the
Bridge console. The first ready matching binding is returned as a full
session key. A later thread selection does not rewrite a receipt. There is no
implicit focus or subsequent vendor action. A missing binding at the startup
deadline is an unknown outcome. An uncertain launch remains recorded and its
terminal still counts against the local launch limits until closed.

Receipts are keyed by the paired device ID and command ID. Repeating the same
request within a listener lifetime returns the same receipt. Changing its
arguments produces a conflict. A random launch epoch fences saved requests
across listener restarts. All receipts are retained for that epoch and new
requests are refused at capacity. A listener accepts up to 32 directory
entries, 1,024 receipts, four launches waiting for a session, and eight open
launch terminals. One terminal may be open per vendor and approved directory.
The startup deadline is 45 seconds. When a response is lost, the device may
query the receipt. The device never resubmits the launch automatically.

## Operator HTTP API

- `GET /api/launch/catalog` returns `enabled`, `epoch`, `projects`, and
  `vendors`. Each catalog item has `id` and `label` fields.
- `POST /api/launch` accepts `epoch`, `command_id`, `project_id`, and `agent_id`.
- `GET /api/launch?epoch=…&command_id=…` reads a receipt for the current device.
  Both receipt endpoints return HTTP 202 for `pending` and 200 for `opened`,
  `failed`, or `unknown`. They carry `command_id`, `status`, `code`, and
  `session`, whose value is null or the opened Bridge session key.

Server-side mapping keeps paths outside the operator projection and lets the
existing hosts enforce native startup and permission behavior. Remote launch
arguments or a new process-hosting service would enlarge the authority of a
paired operator and duplicate those host boundaries. A running graphical
session with Kitty is needed for this version. Resume, automatic retries,
background service launches, and launching a Bridge from the phone are deferred.
