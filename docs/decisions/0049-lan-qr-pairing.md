# ADR 0049: Pair the Android operator directly over the LAN

Date: 2026-12-02

Status: Accepted for local Wi-Fi. Extends ADR 0048.

## Decision

A foreground `deskhelm pair` process binds a single RFC 1918 IPv4 address
(default port 8767). The Android app and computer must be able to reach
one another on the LAN. This listener subscribes to the existing Bridge
operator projection. Starting it or scanning a code never starts an agent
turn. Closing it leaves the Bridge, vendor sessions and local web listener
independent.

The terminal shows a QR code containing the following ASCII URI:

    deskhelm://pair?v=1&host=<IPv4>&port=<port>&pin=<sha256>&code=<one-time-code>

The pin is the lowercase hex SHA-256 digest of the host's DER leaf certificate.
The code is 24 random bytes encoded as 32 unpadded base64url characters. A
fresh code replaces the previous one, expires after 120 seconds and can be
exchanged once. The app scans using its camera and decodes on the phone.
The host encodes the QR locally using libqrencode or, when the shared library
is unavailable, Segno from the optional `pairing` extra. Both encoders use
byte mode for the ASCII URI, and the terminal renderer adds a four-module
quiet zone.

Android verifies the pinned leaf, dates and IP subject alternative name
during the TLS handshake before sending the code. It posts JSON
`{"code":"…"}` to `/api/pair`. The host returns HTTP 201 with a device ID and
random bearer token. A used, replaced or expired code receives 403. Treat
the visible QR as authorization to enroll an operator with access to every
session exposed by the selected Bridge. Give each installation its own
credential and use it only at the paired HTTPS origin. Reject redirects.

The host persists the local TLS identity and hashed device tokens in
owner-only storage. The Android app encrypts its saved pairing with an
Android Keystore key. Connection loss does not consume another code or
replay a command. Local forget removes the phone's credential. Host revoke
invalidates the device credential and cuts its active event stream.

## Scope

The HTTPS listener serves pairing and the authenticated native operator API.
The existing web login token, browser routes, and cookies stay on the web
listener. A change of LAN address or host identity requires a new scan.
Mobile Chrome remains a responsive-layout test. Tailscale handoff and a
public relay have separate transport requirements and field acceptance.
