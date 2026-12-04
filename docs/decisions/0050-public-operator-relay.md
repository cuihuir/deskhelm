# ADR 0050: Relay the pinned Android operator connection through OpenSSH

Date: 2026-12-02

Status: Accepted for the first public IPv4 relay. Extends ADR 0048 and ADR 0049.

## Connection and trust

The project operator or a self-hoster runs the same dedicated OpenSSH service.
An administrator assigns a workstation one public TCP port and registers its
dedicated Ed25519 public key for that port. Workstations share the gateway
SSH listener. Each gets its own HTTPS port. Admission and allocation are
manual in this version.

    Android --> VPS:allocated port -- SSH remote forward --> workstation loopback HTTPS --> Bridge socket
                        ^
               workstation dials VPS:gateway port and verifies the gateway SSH host key

The workstation runs `deskhelm link` beside its session host. It opens a
loopback-only TLS listener on a kernel-assigned port and requests an SSH
remote forward to that listener. Only a positive remote bind acknowledgment
makes the pairing QR available. Losing the tunnel closes its active TCP
channels. Reconnection establishes a fresh forward with backoff. Neither
reconnection nor snapshot replay submits a command. Exiting link withdraws
the forward and leaves local sessions available to their native interfaces.

The relay runs its own sshd configuration, SSH host identity and authorized
keys. An admitted key can publish its assigned TCP listener. The service
disables shell sessions, local and Unix socket forwards and SSH agent
forwarding. The phone needs only the allocated HTTPS endpoint. No management
credential enters the app. The VPS can observe endpoints, timing and volumes
and can disrupt availability. Only the workstation holds the TLS private key.

## Pairing and limits

The ASCII QR uses `deskhelm://pair?v=2&host=<public-ipv4>&port=<allocated-port>&pin=<leaf-sha256>&code=<one-use-code>`.
V1 retains its LAN-only meaning. Public endpoints use globally routable
unicast IPv4 literals outside reserved/special ranges. Both allocated ports
are distinct and in 1024–65535. The phone requires TLS 1.3, the exact leaf
certificate digest, validity dates and the address as an IP SAN before
transmitting the invitation or saved device credential. A substitution
fails even if the replacement certificate would otherwise be trusted.

ADR 0049's 120-second, one-use invitation, hashed per-device token on the
workstation, encrypted credential on Android and local revoke apply here
too. The host scopes the identity and registry to the Bridge and relay
endpoint. The workstation authenticates devices inside pinned TLS. This
reuses the deployed LAN authorization lifecycle. The relay routes by TCP
port and holds neither device tokens nor session state.

The application protocol is the existing operator HTTP/SSE projection.
The endpoint admits up to 24 TLS connections with a 3-second handshake
deadline. It uses the existing request/write deadlines and Android's 16 MiB
per-event and retained-projection limits. SSE delivers a complete event
before applying it. A dropped or oversized snapshot cannot enable a partial
view. A lost command receipt stays unknown until correlated evidence arrives.
There is no offline command queue. The dedicated relay unit bounds processes,
file descriptors and memory. The first version requires a reachable IPv4
address and an available inbound port per connected workstation.

| Interoperability case | Expected outcome |
|---|---|
| Pinned phone redeems a fresh code, then requests a snapshot | 201 with a device credential, then an authenticated view of the selected Bridge |
| Second redemption or revoked device | 403 on redemption or 401 on the operator API; revocation closes the live device stream |
| Broken handshake / incomplete SSE event / lost command receipt | No HTTP credential before peer verification; reconnect for a full view; never resend the command |
| Slow phone or unavailable VPS | The connection can close on its transport deadline; local Bridge and native session continue |

Deployment and key provisioning are documented in the [relay runbook](../../deploy/relay/README.md).
