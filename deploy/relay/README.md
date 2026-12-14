# Self-host a DeskHelm relay

The relay uses a dedicated OpenSSH daemon. The workstation opens an outbound
SSH remote forward to its assigned IPv4 TCP port. Android dials that port
directly and performs pinned HTTPS with the workstation. Phone credentials,
enrollment and the HTTPS key live on the workstation and phone. The relay
sees source and destination addresses, timing, traffic size, and the
workstation SSH key fingerprint. A relay administrator can interrupt or
reroute traffic. Android's HTTPS pin authenticates the workstation even
when the relay is compromised.

```text
Android ─── pinned HTTPS ──► public route on VPS
                                      │
                                      ▼  SSH remote forward
                                DeskHelm workstation
```

Run the same service for a single self-hosted workstation or allocate routes
to explicitly approved workstations. Each allocation uses its own Ed25519
key and a unique TCP port. An SSH key can expose arbitrary bytes on its
assigned port, so allocate access only to workstations you trust.

## Prepare an allocation

Use a Linux systemd host with OpenSSH 9.6 or later, and an externally
reachable IPv4 address. Before setup, check the listening sockets with
`sudo ss -ltnp` and choose two unused unprivileged TCP ports. The examples
use 28767 for SSH ingress and 28768 for the first mobile route. Keep your
administrative SSH connection available during setup.

Generate a dedicated SSH key on the workstation. For unattended operation,
the example uses a key without a passphrase. The private key is created
with mode 0600 and stays on the workstation.

```sh
install -d -m 0700 ~/.config/deskhelm/relay
ssh-keygen -t ed25519 -N '' -f ~/.config/deskhelm/relay/workstation
```

Copy `workstation.pub` to the VPS through your existing authenticated
administrative connection. Keep a record of the key fingerprint, owner and
assigned route port.

## Install the gateway

From `deploy/relay` on the VPS, run the following for a fresh install.
Replace `./workstation.pub` with the copied public key's path. The account
has a no-login shell, an absent home directory, and no usable password.
On Linux the `*` password field is an invalid password hash. A default
password field starting with `!` can cause PAM-free OpenSSH to reject
public-key authentication for the entire account.

```sh
(
    set -eu
    sudo test ! -e /etc/deskhelm-relay
    sudo test ! -e /etc/systemd/system/deskhelm-relay.service
    stage=$(mktemp -d)
    trap 'rm -rf -- "$stage"' EXIT
    ./render-config 28767 /etc/deskhelm-relay/ssh_host_ed25519_key \
        /etc/deskhelm-relay/authorized_keys > "$stage/sshd_config"
    ./authorized-key 28768 ./workstation.pub > "$stage/authorized_keys"
    sudo useradd --system --no-create-home --user-group --password '*' \
        --home-dir /etc/deskhelm-relay/no-home --shell /usr/sbin/nologin \
        deskhelm-relay
    sudo install -d -o root -g root -m 0755 /etc/deskhelm-relay
    sudo ssh-keygen -q -t ed25519 -N '' -f /etc/deskhelm-relay/ssh_host_ed25519_key
    sudo install -o root -g root -m 0600 "$stage/sshd_config" /etc/deskhelm-relay/sshd_config
    sudo install -o root -g root -m 0644 "$stage/authorized_keys" /etc/deskhelm-relay/authorized_keys
    sudo install -o root -g root -m 0644 deskhelm-relay.service /etc/systemd/system/deskhelm-relay.service
    sudo systemctl daemon-reload
    sudo systemctl start deskhelm-relay.service
)
sudo systemctl status deskhelm-relay.service
```

After confirming the daemon is listening on the chosen SSH port, enable it
at boot with `sudo systemctl enable deskhelm-relay.service`.

The unit reads its own configuration and SSH host key from `/etc/deskhelm-relay`.
Keep the key file for the `deskhelm-relay` login in that directory, outside
the regular system SSH public-key search path. If the VPS uses centralized
SSH authorization, exclude this account there as well. Configure the VPS or
provider firewall to admit ingress on the selected SSH and allocation TCP
ports. Use IPv4 for both. An allocation opens a public listener while its
workstation is connected.

The key option `permitlisten="0.0.0.0:PORT"` restricts each SSH key to its
assigned remote listener. The daemon disables shell, command and subsystem
sessions, local TCP forwarding, Unix socket forwarding, tunnels, PTYs,
agent forwarding and X11. The systemd unit bounds memory at 128 MiB, tasks
at 48, and per-process file descriptors at 128. OpenSSH bounds unauthenticated
connections separately and checks long-lived connections with 20-second
keepalives. Use the hosting provider's network controls for traffic limits.

## Link the workstation

Retrieve `/etc/deskhelm-relay/ssh_host_ed25519_key.pub` via the authenticated
administrative SSH connection. Build a dedicated known-hosts file from that
public key on the workstation. Replace the documentation address and ports
with the assigned values.

```sh
relay_ip=203.0.113.8
ssh_port=28767
route_port=28768
read -r key_type key_blob comment < ./ssh_host_ed25519_key.pub
(
    umask 077
    printf '[%s]:%s %s %s\n' "$relay_ip" "$ssh_port" "$key_type" "$key_blob" \
        > ~/.config/deskhelm/relay/known_hosts
)

deskhelm link --relay "$relay_ip" --port "$route_port" --ssh-port "$ssh_port" \
    --identity ~/.config/deskhelm/relay/workstation \
    --known-hosts ~/.config/deskhelm/relay/known_hosts
```

Scan the pairing QR or paste the pairing link in the DeskHelm Android app.
Keep `deskhelm link` running while using the public route.

For a one-command start, save the working `deskhelm link` invocation in
`${XDG_CONFIG_HOME:-$HOME/.config}/deskhelm/relay/connect` as an executable
shell script. Start it with `#!/bin/sh`, followed by `exec deskhelm link`
with your assigned address, ports and key paths. Set the file mode to 0700.
Run `deskhelm relay` in a terminal to display the QR. Enter refreshes the
code and `q` closes the workstation link.

`deskhelm serve` uses this same launcher automatically
alongside Web and LAN. Keep the executable private and owned by your user.
The launcher runs with no terminal and must invoke the current installation's
`deskhelm link` within five seconds. It resolves the endpoint and SSH file
paths through a private inherited Unix socket. Only the Bridge and directory
options on `serve` apply to the combined service. Use `--no-relay` to skip
the launcher, or enter `3` in the running terminal to pair over the tunnel.

## Add, revoke or retire a route

For each additional workstation, choose a unique port and generate a
separate key. Use `./authorized-key PORT WORKSTATION.pub` to generate its
entry. Use `sudoedit /etc/deskhelm-relay/authorized_keys` to add that entry
on a new line. Maintain exactly one entry per key and per port, and open
the matching TCP port in the provider or host firewall. New connections
read the updated key file.

To revoke a workstation, remove its exact entry with `sudoedit`, close
its mobile route in the firewall, and run
`sudo systemctl restart deskhelm-relay.service` to terminate live
connections. The restart briefly interrupts other allocations on that
relay. Revoke phone credentials through the workstation's pairing commands.

To retire the entire service, close its opened firewall ports, then run
`sudo systemctl disable --now deskhelm-relay.service`. Remove
`/etc/systemd/system/deskhelm-relay.service` and run
`sudo systemctl daemon-reload`. Remove the dedicated account with
`sudo userdel deskhelm-relay`. Archive or remove `/etc/deskhelm-relay`
according to your retention policy. Review
`sudo journalctl -u deskhelm-relay.service` for authentication and startup
messages.
