# ADR 0052: Publish verified native terminal presence

Status: Accepted for Linux read-only discovery.

The local startup path (`deskhelm --background`) starts or reuses the user's local Bridge and a single background
discovery process. Bare `deskhelm` checks both before opening the
[connection menu](0062-reattachable-serve.md) with its network listeners. Stopping
discovery releases its leases and leaves vendor terminals and managed hosts
running.

Each vendor adapter identifies live native user sessions from local metadata.
Claude and Grok expose a verified native UUID as `native-<uuid>`. For Codex
the unit of discovery is the user's interactive terminal. A foreground TUI can
exist before Codex creates a saved thread, and its shared daemon can also own
background threads. Publish one `terminal-<uuid>` lease per live terminal,
with a project label and an opaque ID stable for that process's lifetime.
The terminal ID cannot be used as a vendor resume ID. Discover parameterized
launches without collecting prompt text or publishing arguments. Each observed
row has a host connection as its lease. The collector owns
no vendor process. It never submits input, resumes a thread, installs hooks,
reads transcript content, or infers approvals or turn state. A source that
cannot establish a current list may keep its last confirmed leases for a
bounded grace period. Repeated snapshots create no facts or turns.

The optional `presence_only` capability marks these leases. The console
reports `observed` as activity, and operator surfaces describe native sessions
as read-only. Existing managed drivers keep their previous capabilities. A
command targeting a presence lease gets `unsupported` before dispatch.
Abrupt collector disconnect removes that presence. Older Bridge versions lack
these semantics and must be upgraded before enabling discovery.

The ceiling is 12 observed leases per Bridge in addition to the existing
managed host limit. An unavailable inventory expires after 20 seconds
at the next completed scan. Codex foreground terminal presence expires with
the observed TUI. A remaining daemon or an agent child cannot hold that
terminal's lease. Claude and Grok use the Linux user's configured vendor homes.
