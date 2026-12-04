# Mobile Operator Access Through a Thin Relay

Date: 2026-11-25

Status: Research input. This does not accept a remote-access design. Phase 5
still needs an ADR before `deskhelm link`, a relay, or an Android client is
implemented.

## Goal

Run DeskHelm and its agents on the local machine, and use one Android phone
to watch those sessions, approve or reject requests, answer questions, and
submit prompts from any network. A VPS may host one small relay. It must not
become a second Bridge, store transcripts, or sit on top of the proxy
services already running there.

## What exists

Verified in this checkout:

- The Bridge is the control plane. Session hosts own the agent processes.
  Surfaces attach to `bridge.sock`. ADR 0043 leaves remote access to phase 5.
- ADR 0038 reserves one remote app beside the web page. ADR 0040 explicitly
  did not build it. ADR 0036 keeps the page a loopback client.
- The web surface is the operator client to copy. It holds one
  `deskhelm_client` connection, folds the transcript in Python, and sends
  `snapshot`, `sessions`, and `patch` events. The browser posts `focus`,
  `interrupt`, `submit_prompt`, `approve`, `reject`, `answer`, and
  `configure_session` to `/api/control`. It does not create sessions.
- Operator output includes the bounded interaction window (256 KiB per
  session in `deskhelm_core`). Device and voice output stay content-free.
  Tiers on the Unix socket are duty boundaries, not a remote security
  boundary. The target architecture says the real boundary is the entrance
  in front of a surface.
- The page's event stream sets a 5-second socket timeout
  (`bridge/deskhelm_web/http.py`). A large snapshot to a slow phone can drop
  the stream. Authentication is a Bearer token or an HttpOnly cookie, with a
  loopback Host check unless `--allow-remote` is set.

Verified read-only on the operator's VPS, with no configuration changes:

- Debian 13, about 2 GiB RAM, `ip_forward` off, no host firewall rules
  observed. Opening a new port is still subject to the provider's security
  group.
- sing-box is running a VLESS-REALITY inbound and a Hysteria2 inbound. This
  is the proxy the operator called vmess. Its unit, config, and ports stay
  untouched.
- `frps` 0.71.1 is already a shared relay: one token, `transport.tls.force`,
  and a 200 MiB memory cap. Several remote ports are already published.
  Official frp documentation requires every visitor to be another `frpc`
  with that same token. The maintainer states the token must match between
  `frps` and `frpc`. Forcing TLS encrypts the hop to `frps`; `frps` still
  sees the tunneled bytes.

Verified on the development machine:

- Android SDK platform 35, build-tools 35.0.0, cmdline-tools, and `adb` are
  installed under the home directory. No phone was attached. Android Studio
  is not installed. The only JDK is OpenJDK 25.

## Rejected placements

| Placement | Why it loses |
|---|---|
| Publish `deskhelm web --allow-remote` on the internet | Puts prompts, diffs, and approvals on a public port. The page is a desktop SSE client, and the 5-second write timeout is already known to be fragile. |
| Point the phone at the existing `frps` | The phone would hold the shared token and could publish ports beside the proxy. `frps` terminates its own TLS and can read the tunneled stream. Changing its config risks the tunnels already using it. |
| WireGuard hub plus IP forwarding | Inner TLS could hide content, but enabling forwarding on this host changes the network under sing-box. |
| SSH remote forward of the web port | No new daemon, but a mobile network drops the session, and plaintext HTTP would be visible on the VPS. Giving the phone an SSH login is a larger credential than DeskHelm needs. |
| Port the protocol-v2 client to Kotlin | Duplicates reconnect, cursor, privacy filtering, and transcript folding that `deskhelm_client` already owns. |

## Recommended shape

The phone is another operator surface. The local machine remains the only
place that talks to the Bridge and the agents. The VPS splices two outbound
connections and never terminates the DeskHelm session.

```text
Android app                         VPS relay                         local deskhelm link              Bridge
view model + commands               one new TCP port                  one operator client             bridge.sock
  TLS 1.3, home key pinned            pair home and phone               TLS server on the spliced socket
    over TCP it dials itself            forward opaque bytes              fold via deskhelm_client
                                      no DeskHelm state                   no prompts in logs
```

Both the phone and the link dial out. That is what crosses a home NAT. After
the relay splices the sockets, the link is the TLS server and the phone pins
the link's SPKI hash. A compromised relay can drop or delay bytes. It cannot
read them or substitute its own certificate without the phone noticing.

The relay is a separate static process, or a short standard-library program,
with its own credential. Suggested bounds: one home connection, two phones,
1 MiB frames, a 20-second keepalive, and a memory cap around 64 MiB. It does
not change `sysctl`, sing-box, `frps`, or SSH. The first deployment only
adds that process and one port.

The link enrolls a phone. The relay stores a hash of the phone credential,
not the credential. The home credential is the only long-term secret installed
on the VPS. Revoking a phone is a local action that drops the hash and the
live splice.

Inside the TLS session, reuse the web view model rather than inventing a
second control plane:

- Link to phone: `snapshot`, `sessions`, `patch`, command results.
- Phone to link: the same control object `/api/control` accepts, plus a
  catalog read.
- The phone generates `command_id` and does not retry `approve`, `reject`,
  or `answer`.
- Browsing a session does not send `focus`. Focus stays an explicit command
  because voice follows it.
- The transcript stays in memory on the phone. Process death refetches the
  Bridge window. Nothing in this path is durable history.

## Android client

Native Kotlin, one module, Jetpack Compose, minimum SDK 26, target SDK 35.
A foreground service holds the single TLS connection and posts notifications
for a pending approval or question. There is no Firebase push in the first
version: the relay connection is the wake channel, and the local web page
and TUIs still work when the phone is offline.

Approve and reject go through the system biometric prompt before the command
is sent. That is a local guard. The protocol guard remains the Bridge
command envelope.

The app does not start agent processes. Launching Codex, Claude, or Grok
stays on the machine, with the existing directory and sandbox choice. A
later allowlisted launcher can be its own ADR. It is not required to watch,
approve, answer, or assign a prompt to a session that is already open.

## First implementation order

1. Write the phase-5 ADR from this note and accept the threat boundary.
2. Specify the splice frames and the enrollment messages. Keep them smaller
   than the Bridge protocol.
3. Build the relay and `deskhelm link` against a local fake peer. Prove that
   a byte log of the relay contains no prompt, command line, or approval
   detail.
4. Create the Android app only after that contract is stable. Point Gradle
   at JDK 21 if the Android Gradle Plugin in use does not run on JDK 25.
5. Check a real phone on Wi-Fi and on a mobile network: reconnect, approval,
   rejection, question answer, prompt, and a dropped relay.

## Risks

- A lost phone can act as the operator until its credential is revoked.
  Remote wipe of the app credential matters more than a VPS password.
- One spliced session means a second phone waits, unless the relay later
  multiplexes streams. Multiplexing still forwards ciphertext only.
- The Bridge window is not a backlog. A phone that connects after a long
  absence sees the current window, not the missed conversation.
- Installing the relay on the VPS is a later, explicit step. This research
  did not copy, edit, or restart anything there.
