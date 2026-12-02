# ADR 0048: Deliver the mobile operator as an Android application

Date: 2026-12-02

Status: Accepted for the private-network milestone.

## Context

The operator needs an app they can launch on their Android phone. Testing a
narrow desktop page or opening it in mobile Chrome measures responsive
layout. Neither exercises the installed app, Android lifecycle or native
input controls. The Bridge and its existing HTTP operator projection already
supply the session data, folded transcript, open tickets and command outcomes.

## Decision

Ship a launcher APK with native Android views for connection, session
selection, transcript, prompts, approvals and answers. Keep the desktop web
page. Both consumers use the same operator view from the host's existing
`deskhelm web` process. The host remains responsible for folding vendor
events, permissions and canonical command outcomes. The Android app neither
starts agents nor stores a second conversation history.

Start in direct-connect mode. Accept a user-entered host link, extract its
bearer credential into process memory, and address only that origin. Use
system-verified HTTPS for network connections. Local HTTP is limited to
loopback for an explicit ADB reverse tunnel. Never forward credentials on
redirect, log the link or place it in saved activity state. A process restart
requires the link again. Device credentials, pairing and public relay
transport belong to the later transport ADR.

The app reads the host's event stream in the foreground, applies a complete
snapshot before enabling controls, and resumes from a fresh snapshot after
a gap or return from the background. Each write names its session and command
ID. A lost receipt can leave the result unknown. Reconnecting must not
repeat a prompt, approval, rejection or answer. Rotation may retain memory
within the same process.

## Acceptance

Exercise the installed APK on a physical phone. Test the software keyboard,
session selection, command results, approvals, answers, rotation and a
foreground restart against a private host. Use the actual Codex CLI to
check native history continuity. Qualify wireless ADB separately from
Tailscale over Wi-Fi and cellular. Browser tests remain coverage for the
desktop Web surface at different viewport sizes.
