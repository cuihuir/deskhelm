# ADR 0047: Bind Codex controls to one native thread selection

Date: 2026-12-02

Status: Accepted. Applies to the local Codex host in
phase 5. Mobile relay transport and device enrollment are separate decisions.

## Context

A directory can contain two saved Codex conversations. In v0.3.0 the host
opens a Bridge lease with a directory-derived key before it subscribes to a
native thread. A TUI resume changes the thread behind the same lease. A web
page can therefore still address the old key after the operator selects a
different thread. The Bridge cannot distinguish the targets.

## Decision

- Open an actionable lease only after the adapter has confirmed its own
  subscription. Starting the TUI and its proxy must be independent of that
  lease. Native session history stays in Codex.
- Each new selection receives a fresh opaque Bridge session ID, including
  a return to a previous thread or a host restart. An explicit Codex
  `--session-id` supplies a naming prefix with room reserved for the unique
  suffix. Callers discover the full key through the console. Other vendors
  retain their existing behavior.
- Switching from A to B invalidates A before B accepts work. Drop A's open
  tickets and isolate queued controls, in-flight RPC replies and callbacks
  by binding. A control known to be unwritten is undelivered; if a write
  may have reached Codex its outcome can be unknown. Never retarget an
  approval, steer fallback or later result. Keep the TUI usable while a
  selection is unconfirmed.
- A reconnect to the Bridge for the same live host and native selection
  reopens the existing key and reports current requests. An unconfirmed or
  ambiguous native selection cannot accept operator commands. The one-shot
  focus requested by `--voice` applies only to its initial binding.

Codex CLI 0.172.0 rejects a remote TUI resume with explicit launch
permission flags. Apply the selected built-in policy on a new thread.
For a resume, check the returned effective sandbox, approval policy and
reviewer, working directory and workspace roots before accepting the
selection. Retire the old target when Codex falls back to a read-only
history view. A native retry can establish a new lease once writable.

On client reconnect, the Bridge can advertise an ordered subscription
acknowledgment. Enable controls only after the last subscribed stream's
initial state and replay have been applied. A lost command receipt stays
unknown. The browser settles a prompt by its command ID.

## Verification

Exercise A to B to A in one directory, a late old command and RPC result,
an explicit name reused by a second host, an empty thread before its first
native prompt, and a Bridge restart with a pending request. A native CLI
round trip also checks the operator message appears once in the same vendor
thread. Record the observed runtime version and distinguish scripted, native
and physical-phone evidence.
